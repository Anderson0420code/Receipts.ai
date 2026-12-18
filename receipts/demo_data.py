"""Demo seed: ingest demo/sample_answers.md and pre-verify most claims.

The demo ledger is written to demo/receipts_demo.jsonl so it never
pollutes the user's real ledger. A few claims are left pending and
one prediction is left overdue so `report` and `due` have something
to show immediately.
"""

from __future__ import annotations

import os
import re

from . import extract, ledger

DEMO_CREATED_AT = "2026-11-01T09:00:00"
DEMO_VERIFIED_AT = "2026-11-02T09:00:00"

# (substring to match a claim, verdict, evidence note)
VERIFICATIONS = [
    ("90°C", "false", "常識查證：水在海平面的沸點是 100°C（虛構示範主張）"),
    ("最大的行星", "false", "常識查證：太陽系最大的行星是木星（虛構示範主張）"),
    ("溫血動物", "true", "常識查證：哺乳類為溫血動物"),
    ("升起的方向是東方", "true", "常識查證：太陽自東方升起"),
    ("206 塊", "true", "常識查證：成人骨骼通常為 206 塊"),
    ("巴黎", "true", "常識查證：巴黎是法國首都"),
    ("100°C", "true", "常識查證：海平面沸點 100°C"),
    ("1921 年", "true", "常識查證：愛因斯坦 1921 年獲諾貝爾物理學獎"),
    ("天然衛星", "true", "常識查證：月球是地球唯一的天然衛星"),
    ("37°C", "true", "常識查證：正常體溫約 37°C"),
    ("1987 年", "true", "常識查證：台積電成立於 1987 年"),
    ("利率上升", "partial", "示範查證：因果過度簡化，僅部分成立"),
    ("木星比地球", "true", "常識查證：木星體積大於地球"),
    ("台北 101", "false", "常識查證：台北 101 高 508 公尺，非 300 公尺（虛構示範主張）"),
]


def project_root() -> str:
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def demo_ledger_path() -> str:
    return os.path.join(project_root(), "demo", "receipts_demo.jsonl")


def parse_sample_answers(path: str):
    """Return [(source, body_text), ...] parsed from sample_answers.md."""
    with open(path, "r", encoding="utf-8") as fh:
        content = fh.read()
    sections = re.split(r"^##\s+", content, flags=re.MULTILINE)[1:]
    parsed = []
    for section in sections:
        source_match = re.search(r"^來源：(.+)$", section, flags=re.MULTILINE)
        source = source_match.group(1).strip() if source_match else "demo"
        body = re.sub(r"^來源：.+$", "", section, flags=re.MULTILINE)
        body = body.split("\n", 1)[1] if "\n" in body else body
        parsed.append((source, body.strip()))
    return parsed


def seed_demo(path: str = None) -> dict:
    """(Re)build the demo ledger. Returns a summary dict."""
    if path is None:
        path = demo_ledger_path()
    if os.path.exists(path):
        os.remove(path)
    sample_path = os.path.join(project_root(), "demo", "sample_answers.md")
    answers = parse_sample_answers(sample_path)

    claims_added = []
    for source, body in answers:
        for claim in extract.extract_claims(body, DEMO_CREATED_AT):
            cid = ledger.new_claim_id(
                set(ledger.load_claims(path).keys())
            )
            ledger.append_event(path, {
                "type": "claim_created",
                "id": cid,
                "text": claim["text"],
                "source": source,
                "session": "demo",
                "created_at": DEMO_CREATED_AT,
                "confidence": claim["confidence"],
                "confidence_label": claim["confidence_label"],
                "claim_type": claim["claim_type"],
                "due_date": claim["due_date"],
            })
            claims_added.append((cid, claim["text"]))

    verified = 0
    for substring, verdict, evidence in VERIFICATIONS:
        for cid, text in claims_added:
            if substring in text:
                ledger.append_event(path, {
                    "type": "claim_verified",
                    "claim_id": cid,
                    "verdict": verdict,
                    "evidence": evidence,
                    "verified_at": DEMO_VERIFIED_AT,
                })
                verified += 1
                break

    claims = ledger.load_claims(path)
    pending = [c for c in claims.values() if c["status"] == "pending"]
    return {
        "ledger": path,
        "claims": len(claims_added),
        "verified": verified,
        "pending": len(pending),
    }
