"""Calibration statistics and report rendering (text / Markdown / HTML).

Outcome scoring: true=1, partial=0.5, false=0. ``unverifiable``
claims are excluded from accuracy and Brier score but counted
separately. See DESIGN.md for the reasoning behind partial=0.5.
"""

from __future__ import annotations

import html
import math
from datetime import date, datetime

OUTCOME = {"true": 1.0, "partial": 0.5, "false": 0.0}

BUCKETS = [
    (0.30, 0.50, "[0.30–0.50)"),
    (0.50, 0.70, "[0.50–0.70)"),
    (0.70, 0.85, "[0.70–0.85)"),
    (0.85, 0.95, "[0.85–0.95)"),
    (0.95, 1.01, "[0.95–1.00]"),
]


def _scored(claims):
    return [c for c in claims if c.get("verdict") in OUTCOME]


def _accuracy(scored):
    if not scored:
        return None
    return sum(OUTCOME[c["verdict"]] for c in scored) / len(scored)


def _brier(scored):
    if not scored:
        return None
    return sum(
        (c["confidence"] - OUTCOME[c["verdict"]]) ** 2 for c in scored
    ) / len(scored)


def _mean_confidence(scored):
    if not scored:
        return None
    return sum(c["confidence"] for c in scored) / len(scored)


def bucket_stats(scored):
    rows = []
    for lo, hi, label in BUCKETS:
        members = [c for c in scored if lo <= c["confidence"] < hi]
        if members:
            rows.append({
                "label": label,
                "n": len(members),
                "mean_confidence": _mean_confidence(members),
                "accuracy": _accuracy(members),
            })
        else:
            rows.append({
                "label": label, "n": 0,
                "mean_confidence": None, "accuracy": None,
            })
    return rows


def source_stats(claims):
    by_source = {}
    for c in claims:
        by_source.setdefault(c.get("source", ""), []).append(c)
    rows = []
    for source in sorted(by_source):
        group = by_source[source]
        scored = _scored(group)
        acc = _accuracy(scored)
        mc = _mean_confidence(scored)
        rows.append({
            "source": source,
            "total": len(group),
            "verified": sum(1 for c in group if c["status"] == "verified"),
            "scored": len(scored),
            "unverifiable": sum(
                1 for c in group if c.get("verdict") == "unverifiable"
            ),
            "pending": sum(1 for c in group if c["status"] == "pending"),
            "accuracy": acc,
            "mean_confidence": mc,
            "brier": _brier(scored),
            "overconfidence": (mc - acc) if (mc is not None and acc is not None) else None,
        })
    return rows


def compute_stats(claims, today=None):
    """claims: list of claim dicts from ledger.replay."""
    if today is None:
        today = date.today()
    scored = _scored(claims)
    acc = _accuracy(scored)
    mc = _mean_confidence(scored)
    pending = [c for c in claims if c["status"] == "pending"]
    oldest_days = None
    if pending:
        ages = []
        for c in pending:
            try:
                created = datetime.fromisoformat(c["created_at"]).date()
                ages.append((today - created).days)
            except (ValueError, TypeError):
                pass
        if ages:
            oldest_days = max(ages)
    overdue = [
        c for c in pending
        if c.get("due_date") and c["due_date"] < today.isoformat()
    ]
    return {
        "total": len(claims),
        "verified": sum(1 for c in claims if c["status"] == "verified"),
        "scored": len(scored),
        "unverifiable": sum(
            1 for c in claims if c.get("verdict") == "unverifiable"
        ),
        "pending": len(pending),
        "accuracy": acc,
        "mean_confidence": mc,
        "brier": _brier(scored),
        "overconfidence": (mc - acc) if (mc is not None and acc is not None) else None,
        "buckets": bucket_stats(scored),
        "sources": source_stats(claims),
        "oldest_pending_days": oldest_days,
        "overdue": overdue,
        "pending_claims": pending,
        "today": today.isoformat(),
    }


def _fmt_pct(value):
    return "—" if value is None else f"{value * 100:.1f}%"


def _fmt_num(value, digits=4):
    return "—" if value is None else f"{value:.{digits}f}"


def _overconf_text(value):
    if value is None:
        return "—"
    sign = "+" if value > 0 else ""
    note = "過度自信" if value > 0.05 else ("自信不足" if value < -0.05 else "大致校準")
    return f"{sign}{value:.3f}（{note}）"


# ---------------------------------------------------------------------------
# Text report
# ---------------------------------------------------------------------------

def render_text(stats) -> str:
    lines = []
    lines.append("Receipts 對帳報告")
    lines.append("=" * 40)
    lines.append(f"主張總數：{stats['total']}（已核銷 {stats['verified']}、"
                 f"待核銷 {stats['pending']}、無法驗證 {stats['unverifiable']}）")
    lines.append(f"整體正確率：{_fmt_pct(stats['accuracy'])}"
                 f"（計分樣本 {stats['scored']} 條）")
    lines.append(f"平均信心度：{_fmt_num(stats['mean_confidence'], 3)}")
    lines.append(f"Brier score：{_fmt_num(stats['brier'])}（越低越好）")
    lines.append(f"過度自信指數：{_overconf_text(stats['overconfidence'])}")
    if stats["oldest_pending_days"] is not None:
        lines.append(f"最舊待核銷主張已擱置 {stats['oldest_pending_days']} 天")
    if stats["overdue"]:
        lines.append(f"過期未核銷預測：{len(stats['overdue'])} 條（用 due 指令查看）")
    lines.append("")
    lines.append("校準分桶（平均信心度 vs 實際正確率）")
    lines.append("-" * 40)
    for b in stats["buckets"]:
        if b["n"] == 0:
            lines.append(f"{b['label']}  n=0")
        else:
            lines.append(
                f"{b['label']}  n={b['n']}  信心 {_fmt_num(b['mean_confidence'], 3)}"
                f"  正確率 {_fmt_pct(b['accuracy'])}"
            )
    lines.append("")
    lines.append("各來源對照")
    lines.append("-" * 40)
    for s in stats["sources"]:
        lines.append(
            f"{s['source']}：主張 {s['total']}、已核銷 {s['verified']}、"
            f"正確率 {_fmt_pct(s['accuracy'])}、Brier {_fmt_num(s['brier'])}、"
            f"過度自信 {_overconf_text(s['overconfidence'])}"
        )
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Markdown report
# ---------------------------------------------------------------------------

def render_markdown(stats) -> str:
    lines = []
    lines.append("# Receipts 對帳報告")
    lines.append("")
    lines.append(f"產生日期：{stats['today']}")
    lines.append("")
    lines.append("## 總覽")
    lines.append("")
    lines.append("| 指標 | 數值 |")
    lines.append("|---|---|")
    lines.append(f"| 主張總數 | {stats['total']} |")
    lines.append(f"| 已核銷 | {stats['verified']} |")
    lines.append(f"| 待核銷 | {stats['pending']} |")
    lines.append(f"| 無法驗證 | {stats['unverifiable']} |")
    lines.append(f"| 整體正確率 | {_fmt_pct(stats['accuracy'])} |")
    lines.append(f"| 平均信心度 | {_fmt_num(stats['mean_confidence'], 3)} |")
    lines.append(f"| Brier score | {_fmt_num(stats['brier'])} |")
    lines.append(f"| 過度自信指數 | {_overconf_text(stats['overconfidence'])} |")
    if stats["oldest_pending_days"] is not None:
        lines.append(f"| 最舊待核銷擱置天數 | {stats['oldest_pending_days']} 天 |")
    lines.append("")
    lines.append("## 校準分桶")
    lines.append("")
    lines.append("| 信心區間 | 樣本數 | 平均信心度 | 實際正確率 |")
    lines.append("|---|---|---|---|")
    for b in stats["buckets"]:
        lines.append(
            f"| {b['label']} | {b['n']} | {_fmt_num(b['mean_confidence'], 3)} "
            f"| {_fmt_pct(b['accuracy'])} |"
        )
    lines.append("")
    lines.append("## 各來源對照")
    lines.append("")
    lines.append("| 來源 | 主張 | 已核銷 | 正確率 | Brier | 過度自信指數 |")
    lines.append("|---|---|---|---|---|---|")
    for s in stats["sources"]:
        lines.append(
            f"| {s['source']} | {s['total']} | {s['verified']} "
            f"| {_fmt_pct(s['accuracy'])} | {_fmt_num(s['brier'])} "
            f"| {_overconf_text(s['overconfidence'])} |"
        )
    if stats["pending_claims"]:
        lines.append("")
        lines.append("## 待核銷主張")
        lines.append("")
        for c in stats["pending_claims"]:
            due = f"（到期 {c['due_date']}）" if c.get("due_date") else ""
            lines.append(f"- `{c['id']}` [{c['source']}] {c['text']}{due}")
    lines.append("")
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# SVG reliability diagram + HTML report
# ---------------------------------------------------------------------------

def render_svg(buckets, width=520, height=420) -> str:
    pad_l, pad_r, pad_t, pad_b = 56, 20, 24, 48
    plot_w = width - pad_l - pad_r
    plot_h = height - pad_t - pad_b

    def x(v):
        return pad_l + v * plot_w

    def y(v):
        return pad_t + (1 - v) * plot_h

    parts = []
    parts.append(
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
        f'viewBox="0 0 {width} {height}" role="img" '
        f'aria-label="Reliability diagram">'
    )
    parts.append(
        f'<rect x="{pad_l}" y="{pad_t}" width="{plot_w}" height="{plot_h}" '
        f'fill="none" stroke="#888" stroke-width="1"/>'
    )
    # gridlines + axis labels
    for v in (0.0, 0.25, 0.5, 0.75, 1.0):
        parts.append(
            f'<line x1="{x(v):.1f}" y1="{pad_t}" x2="{x(v):.1f}" '
            f'y2="{pad_t + plot_h}" stroke="#ccc" stroke-width="0.5"/>'
        )
        parts.append(
            f'<line x1="{pad_l}" y1="{y(v):.1f}" x2="{pad_l + plot_w}" '
            f'y2="{y(v):.1f}" stroke="#ccc" stroke-width="0.5"/>'
        )
        parts.append(
            f'<text x="{x(v):.1f}" y="{pad_t + plot_h + 18}" font-size="11" '
            f'text-anchor="middle" fill="currentColor">{v:.2f}</text>'
        )
        parts.append(
            f'<text x="{pad_l - 8}" y="{y(v) + 4:.1f}" font-size="11" '
            f'text-anchor="end" fill="currentColor">{v:.2f}</text>'
        )
    # perfect calibration diagonal
    parts.append(
        f'<line x1="{x(0):.1f}" y1="{y(0):.1f}" x2="{x(1):.1f}" y2="{y(1):.1f}" '
        f'stroke="#e67e22" stroke-width="1.5" stroke-dasharray="5,4"/>'
    )
    # data points
    for b in buckets:
        if b["n"] == 0 or b["mean_confidence"] is None:
            continue
        r = min(16, 4 + math.sqrt(b["n"]) * 2)
        cx, cy = x(b["mean_confidence"]), y(b["accuracy"])
        parts.append(
            f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="{r:.1f}" fill="#3b82f6" '
            f'fill-opacity="0.75" stroke="#1d4ed8" stroke-width="1">'
            f'<title>{html.escape(b["label"])} n={b["n"]} '
            f'信心 {b["mean_confidence"]:.3f} 正確率 {b["accuracy"]:.3f}</title></circle>'
        )
        parts.append(
            f'<text x="{cx:.1f}" y="{cy - r - 4:.1f}" font-size="11" '
            f'text-anchor="middle" fill="currentColor">n={b["n"]}</text>'
        )
    parts.append(
        f'<text x="{pad_l + plot_w / 2:.1f}" y="{height - 8}" font-size="12" '
        f'text-anchor="middle" fill="currentColor">平均信心度</text>'
    )
    parts.append(
        f'<text x="16" y="{pad_t + plot_h / 2:.1f}" font-size="12" '
        f'text-anchor="middle" fill="currentColor" '
        f'transform="rotate(-90 16 {pad_t + plot_h / 2:.1f})">實際正確率</text>'
    )
    parts.append("</svg>")
    return "\n".join(parts)


def render_html(stats) -> str:
    esc = html.escape
    bucket_rows = "\n".join(
        f"<tr><td>{esc(b['label'])}</td><td>{b['n']}</td>"
        f"<td>{_fmt_num(b['mean_confidence'], 3)}</td>"
        f"<td>{_fmt_pct(b['accuracy'])}</td></tr>"
        for b in stats["buckets"]
    )
    source_rows = "\n".join(
        f"<tr><td>{esc(s['source'])}</td><td>{s['total']}</td>"
        f"<td>{s['verified']}</td><td>{_fmt_pct(s['accuracy'])}</td>"
        f"<td>{_fmt_num(s['brier'])}</td>"
        f"<td>{esc(_overconf_text(s['overconfidence']))}</td></tr>"
        for s in stats["sources"]
    )
    if stats["pending_claims"]:
        pending_items = "\n".join(
            f"<li><code>{esc(c['id'])}</code> [{esc(c['source'])}] "
            f"{esc(c['text'])}"
            + (f"（到期 {esc(c['due_date'])}）" if c.get("due_date") else "")
            + "</li>"
            for c in stats["pending_claims"]
        )
        pending_block = f"<h2>待核銷主張</h2>\n<ul>\n{pending_items}\n</ul>"
    else:
        pending_block = "<h2>待核銷主張</h2>\n<p>全部核銷完畢。</p>"
    svg = render_svg(stats["buckets"])
    return f"""<!DOCTYPE html>
<html lang="zh-Hant">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Receipts 對帳報告</title>
<style>
  :root {{ color-scheme: light dark; }}
  body {{ font-family: -apple-system, "Segoe UI", "Noto Sans TC", sans-serif;
         max-width: 820px; margin: 2rem auto; padding: 0 1rem; line-height: 1.6; }}
  table {{ border-collapse: collapse; width: 100%; margin: 1rem 0; }}
  th, td {{ border: 1px solid #9995; padding: 0.4rem 0.6rem; text-align: left; }}
  th {{ background: #8882; }}
  .cards {{ display: flex; flex-wrap: wrap; gap: 0.8rem; margin: 1rem 0; }}
  .card {{ border: 1px solid #9995; border-radius: 8px; padding: 0.8rem 1rem;
           min-width: 140px; }}
  .card .v {{ font-size: 1.4rem; font-weight: 700; }}
  .card .k {{ font-size: 0.85rem; opacity: 0.75; }}
  code {{ font-size: 0.9em; }}
  .note {{ opacity: 0.75; font-size: 0.9rem; }}
</style>
</head>
<body>
<h1>Receipts 對帳報告</h1>
<p class="note">產生日期：{esc(stats['today'])}。對角虛線為完美校準；點在線下方表示過度自信，上方表示自信不足；點大小依樣本數。</p>
<div class="cards">
  <div class="card"><div class="v">{stats['total']}</div><div class="k">主張總數</div></div>
  <div class="card"><div class="v">{_fmt_pct(stats['accuracy'])}</div><div class="k">整體正確率</div></div>
  <div class="card"><div class="v">{_fmt_num(stats['brier'])}</div><div class="k">Brier score</div></div>
  <div class="card"><div class="v">{esc(_overconf_text(stats['overconfidence']))}</div><div class="k">過度自信指數</div></div>
  <div class="card"><div class="v">{stats['pending']}</div><div class="k">待核銷</div></div>
</div>
<h2>校準圖（Reliability Diagram）</h2>
{svg}
<h2>校準分桶</h2>
<table>
<tr><th>信心區間</th><th>樣本數</th><th>平均信心度</th><th>實際正確率</th></tr>
{bucket_rows}
</table>
<h2>各來源對照</h2>
<table>
<tr><th>來源</th><th>主張</th><th>已核銷</th><th>正確率</th><th>Brier</th><th>過度自信指數</th></tr>
{source_rows}
</table>
{pending_block}
<p class="note">計分方式：true=1、partial=0.5、false=0；unverifiable 不計入正確率與 Brier。信心度由主張的語氣（hedge 詞）判讀，是語氣代理而非模型內部機率。</p>
</body>
</html>
"""
