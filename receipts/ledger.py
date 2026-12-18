"""Append-only JSONL ledger with a SHA-256 hash chain.

Every event carries ``prev_hash`` and ``hash`` where
``hash = sha256(prev_hash + canonical_json(event_without_hash))``.
Tampering with any recorded event breaks the chain and is caught
by :func:`audit`.
"""

from __future__ import annotations

import hashlib
import json
import os
import uuid

GENESIS_HASH = "0" * 64

VERDICTS = ("true", "false", "partial", "unverifiable")


def canonical_json(obj) -> str:
    return json.dumps(obj, sort_keys=True, ensure_ascii=False,
                      separators=(",", ":"))


def compute_hash(prev_hash: str, event_without_hash: dict) -> str:
    payload = prev_hash + canonical_json(event_without_hash)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def read_events(path: str) -> list:
    """Read all events from the ledger. Missing file -> empty list."""
    if not os.path.exists(path):
        return []
    events = []
    with open(path, "r", encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if line:
                events.append(json.loads(line))
    return events


def last_hash(path: str) -> str:
    events = read_events(path)
    if not events:
        return GENESIS_HASH
    return events[-1].get("hash", GENESIS_HASH)


def append_event(path: str, event: dict) -> dict:
    """Append one event, filling in prev_hash/hash. Returns stored event."""
    stored = dict(event)
    stored["prev_hash"] = last_hash(path)
    stored["hash"] = compute_hash(stored["prev_hash"], stored)
    parent = os.path.dirname(os.path.abspath(path))
    os.makedirs(parent, exist_ok=True)
    with open(path, "a", encoding="utf-8") as fh:
        fh.write(json.dumps(stored, ensure_ascii=False) + "\n")
    return stored


def new_claim_id(existing_ids) -> str:
    while True:
        cid = uuid.uuid4().hex[:8]
        if cid not in existing_ids:
            return cid


def audit(path: str):
    """Verify the hash chain. Returns (ok, message, event_count)."""
    if not os.path.exists(path):
        return True, "帳本不存在，視為空帳本（鏈完整）", 0
    prev = GENESIS_HASH
    count = 0
    with open(path, "r", encoding="utf-8") as fh:
        for lineno, line in enumerate(fh, start=1):
            line = line.strip()
            if not line:
                continue
            count += 1
            try:
                event = json.loads(line)
            except json.JSONDecodeError:
                return False, f"第 {lineno} 行不是合法 JSON", count
            if event.get("prev_hash") != prev:
                return False, f"第 {lineno} 行 prev_hash 與前一筆 hash 不符（鏈斷裂）", count
            recorded = event.get("hash")
            body = {k: v for k, v in event.items() if k != "hash"}
            expected = compute_hash(prev, body)
            if recorded != expected:
                return False, f"第 {lineno} 行 hash 不符，內容可能已被竄改", count
            prev = recorded
    return True, f"hash chain 完整，共 {count} 筆事件", count


def replay(events: list) -> dict:
    """Fold events into claim state. Returns {claim_id: claim_dict}."""
    claims = {}
    for event in events:
        etype = event.get("type")
        if etype == "claim_created":
            claims[event["id"]] = {
                "id": event["id"],
                "text": event.get("text", ""),
                "source": event.get("source", ""),
                "session": event.get("session"),
                "created_at": event.get("created_at", ""),
                "confidence": event.get("confidence", 0.85),
                "confidence_label": event.get("confidence_label", "assertive"),
                "claim_type": event.get("claim_type", "fact"),
                "due_date": event.get("due_date"),
                "verifications": [],
                "verdict": None,
                "status": "pending",
            }
        elif etype == "claim_verified":
            cid = event.get("claim_id")
            if cid in claims:
                claims[cid]["verifications"].append({
                    "verdict": event.get("verdict"),
                    "evidence": event.get("evidence", ""),
                    "verified_at": event.get("verified_at", ""),
                })
                claims[cid]["verdict"] = event.get("verdict")
                claims[cid]["status"] = "verified"
    return claims


def load_claims(path: str) -> dict:
    return replay(read_events(path))


def find_claim(claims: dict, claim_id: str):
    """Exact match, else unique prefix match. Returns claim or None."""
    if claim_id in claims:
        return claims[claim_id]
    matches = [c for cid, c in claims.items() if cid.startswith(claim_id)]
    if len(matches) == 1:
        return matches[0]
    return None
