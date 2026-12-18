"""Receipts command-line interface."""

from __future__ import annotations

import argparse
import os
import sys
from datetime import datetime

from . import demo_data, extract, ledger, report


def _now_iso() -> str:
    return datetime.now().replace(microsecond=0).isoformat()


def _resolve_ledger(args) -> str:
    return (
        getattr(args, "ledger", None)
        or os.environ.get("RECEIPTS_LEDGER")
        or "receipts.jsonl"
    )


def _add_claim(path, claim, source, session, created_at):
    existing = set(ledger.load_claims(path).keys())
    cid = ledger.new_claim_id(existing)
    ledger.append_event(path, {
        "type": "claim_created",
        "id": cid,
        "text": claim["text"],
        "source": source,
        "session": session,
        "created_at": created_at,
        "confidence": claim["confidence"],
        "confidence_label": claim["confidence_label"],
        "claim_type": claim["claim_type"],
        "due_date": claim["due_date"],
    })
    return cid


def _truncate(text, limit=60):
    return text if len(text) <= limit else text[:limit - 1] + "…"


def cmd_ingest(args) -> int:
    path = _resolve_ledger(args)
    if args.file == "-":
        text = sys.stdin.read()
    else:
        with open(args.file, "r", encoding="utf-8") as fh:
            text = fh.read()
    created_at = f"{args.date}T00:00:00" if args.date else _now_iso()
    claims = extract.extract_claims(text, created_at)
    if not claims:
        print("沒有抽出任何主張（可能全是問句、寒暄或太短的句子）。")
        return 0
    print(f"新增 {len(claims)} 條主張（來源：{args.source}）：")
    for claim in claims:
        cid = _add_claim(path, claim, args.source, args.session, created_at)
        print(f"  {cid}  [{claim['confidence']:.2f} {claim['confidence_label']}]"
              f"  {claim['claim_type']:<10}  {_truncate(claim['text'])}")
    return 0


def cmd_add(args) -> int:
    path = _resolve_ledger(args)
    created_at = _now_iso()
    if args.confidence is not None:
        confidence = max(0.0, min(1.0, args.confidence))
        label = extract.label_for_confidence(confidence)
    else:
        confidence, label = extract.read_confidence(args.text)
    ctype = extract.classify(args.text)
    due = args.due
    if due is None and ctype == "prediction":
        due = extract.parse_due_date(
            args.text, datetime.fromisoformat(created_at).date()
        )
    cid = _add_claim(path, {
        "text": args.text,
        "confidence": confidence,
        "confidence_label": label,
        "claim_type": ctype,
        "due_date": due,
    }, args.source, args.session, created_at)
    print(f"已新增主張 {cid}：[{confidence:.2f} {label}] {ctype}  {args.text}")
    if due:
        print(f"  到期日：{due}")
    return 0


def cmd_list(args) -> int:
    path = _resolve_ledger(args)
    claims = list(ledger.load_claims(path).values())
    if args.pending:
        claims = [c for c in claims if c["status"] == "pending"]
    if args.verified:
        claims = [c for c in claims if c["status"] == "verified"]
    if args.source:
        claims = [c for c in claims if c["source"] == args.source]
    if not claims:
        print("（沒有符合條件的主張）")
        return 0
    for c in claims:
        status = c["verdict"] if c["status"] == "verified" else "pending"
        print(f"{c['id']}  [{status:<12}]  [{c['confidence']:.2f}]"
              f"  {c['source']}  {_truncate(c['text'])}")
    return 0


def cmd_show(args) -> int:
    path = _resolve_ledger(args)
    claims = ledger.load_claims(path)
    claim = ledger.find_claim(claims, args.id)
    if claim is None:
        print(f"找不到主張 {args.id}（或前綴不唯一）。", file=sys.stderr)
        return 1
    print(f"ID：{claim['id']}")
    print(f"主張：{claim['text']}")
    print(f"來源：{claim['source']}" + (f"（session: {claim['session']}）"
                                       if claim["session"] else ""))
    print(f"建立：{claim['created_at']}")
    print(f"信心度：{claim['confidence']:.2f}（{claim['confidence_label']}）")
    print(f"類型：{claim['claim_type']}")
    print(f"到期日：{claim['due_date'] or '—'}")
    print(f"狀態：{claim['status']}")
    if claim["verifications"]:
        print("核銷紀錄：")
        for v in claim["verifications"]:
            print(f"  - {v['verified_at']}  {v['verdict']}  {v['evidence']}")
    return 0


def cmd_verify(args) -> int:
    path = _resolve_ledger(args)
    claims = ledger.load_claims(path)
    claim = ledger.find_claim(claims, args.id)
    if claim is None:
        print(f"找不到主張 {args.id}（或前綴不唯一）。", file=sys.stderr)
        return 1
    ledger.append_event(path, {
        "type": "claim_verified",
        "claim_id": claim["id"],
        "verdict": args.verdict,
        "evidence": args.evidence or "",
        "verified_at": _now_iso(),
    })
    print(f"已核銷 {claim['id']}：{args.verdict}  {_truncate(claim['text'])}")
    return 0


def cmd_due(args) -> int:
    path = _resolve_ledger(args)
    claims = list(ledger.load_claims(path).values())
    stats = report.compute_stats(claims)
    if not stats["overdue"]:
        print("沒有過期未核銷的預測。")
        return 0
    print(f"過期未核銷預測（{len(stats['overdue'])} 條）：")
    for c in stats["overdue"]:
        print(f"  {c['id']}  到期 {c['due_date']}  [{c['source']}]"
              f"  {_truncate(c['text'])}")
    return 0


def cmd_report(args) -> int:
    path = _resolve_ledger(args)
    claims = list(ledger.load_claims(path).values())
    stats = report.compute_stats(claims)
    if args.md is not None:
        content = report.render_markdown(stats)
        if args.md == "-":
            print(content)
        else:
            with open(args.md, "w", encoding="utf-8") as fh:
                fh.write(content)
            print(f"Markdown 報告已寫入 {args.md}")
    elif args.html is not None:
        content = report.render_html(stats)
        target = "receipts_report.html" if args.html == "-" else args.html
        with open(target, "w", encoding="utf-8") as fh:
            fh.write(content)
        print(f"HTML 報告已寫入 {target}")
    else:
        print(report.render_text(stats))
    return 0


def cmd_audit(args) -> int:
    path = _resolve_ledger(args)
    ok, message, _count = ledger.audit(path)
    print(("✓ " if ok else "✗ ") + message)
    return 0 if ok else 1


def cmd_demo(args) -> int:
    summary = demo_data.seed_demo()
    demo_path = summary["ledger"]
    print(f"Demo 帳本已建立：{demo_path}")
    print(f"主張 {summary['claims']} 條，已核銷 {summary['verified']} 條，"
          f"待核銷 {summary['pending']} 條。")
    print("接著可以跑：")
    print(f"  python3 receipts.py --ledger {demo_path} report")
    print(f"  python3 receipts.py --ledger {demo_path} report --html demo_report.html")
    print(f"  python3 receipts.py --ledger {demo_path} due")
    print(f"  python3 receipts.py --ledger {demo_path} audit")
    return 0


def build_parser() -> argparse.ArgumentParser:
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--ledger", default=argparse.SUPPRESS,
                        help="帳本路徑（預設 ./receipts.jsonl，或環境變數 RECEIPTS_LEDGER）")

    parser = argparse.ArgumentParser(
        prog="receipts",
        description="Receipts — AI 主張對帳系統：AI 說過的話，都要對帳。",
        parents=[common],
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("ingest", parents=[common], help="從文字檔抽取主張並寫入帳本")
    p.add_argument("file", help="文字檔路徑，- 表示 stdin")
    p.add_argument("--source", required=True, help="來源名稱（哪個 AI）")
    p.add_argument("--session", default=None)
    p.add_argument("--date", default=None, help="主張日期 YYYY-MM-DD（預設今天）")
    p.set_defaults(func=cmd_ingest)

    p = sub.add_parser("add", parents=[common], help="手動新增一條主張")
    p.add_argument("text")
    p.add_argument("--source", required=True)
    p.add_argument("--session", default=None)
    p.add_argument("--confidence", type=float, default=None)
    p.add_argument("--due", default=None, help="到期日 YYYY-MM-DD")
    p.set_defaults(func=cmd_add)

    p = sub.add_parser("list", parents=[common], help="列出主張")
    p.add_argument("--pending", action="store_true")
    p.add_argument("--verified", action="store_true")
    p.add_argument("--source", default=None)
    p.set_defaults(func=cmd_list)

    p = sub.add_parser("show", parents=[common], help="顯示單條主張詳情")
    p.add_argument("id")
    p.set_defaults(func=cmd_show)

    p = sub.add_parser("verify", parents=[common], help="核銷一條主張")
    p.add_argument("id")
    p.add_argument("--verdict", required=True,
                   choices=list(ledger.VERDICTS))
    p.add_argument("--evidence", default=None, help="證據 URL 或備註")
    p.set_defaults(func=cmd_verify)

    p = sub.add_parser("due", parents=[common], help="列出過期未核銷的預測")
    p.set_defaults(func=cmd_due)

    p = sub.add_parser("report", parents=[common], help="產生校準報告")
    p.add_argument("--md", nargs="?", const="-", default=None,
                   help="輸出 Markdown（可給檔名，省略則印到終端）")
    p.add_argument("--html", nargs="?", const="-", default=None,
                   help="輸出 HTML（可給檔名，省略則寫 receipts_report.html）")
    p.set_defaults(func=cmd_report)

    p = sub.add_parser("audit", parents=[common], help="驗證 hash chain 完整性")
    p.set_defaults(func=cmd_audit)

    p = sub.add_parser("demo", parents=[common], help="載入示範資料")
    p.set_defaults(func=cmd_demo)

    return parser


def main(argv=None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return args.func(args)
