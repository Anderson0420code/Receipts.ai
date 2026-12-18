"""Rule-based claim extraction and confidence reading.

No LLM involved: sentences are scored with transparent lexical
signals (numbers, comparisons, causal markers, copulas, proper
nouns) and confidence is read from hedge words. See DESIGN.md for
why this trade-off was chosen and what it cannot do.
"""

from __future__ import annotations

import re
from datetime import date, datetime, timedelta

# ---------------------------------------------------------------------------
# Sentence splitting
# ---------------------------------------------------------------------------

_ABBREVIATIONS = [
    "Mr", "Mrs", "Ms", "Dr", "Prof", "Sr", "Jr", "St", "vs", "etc",
    "e.g", "i.e", "U.S", "U.K", "approx", "Fig", "No",
]
_PLACEHOLDER = "\u0001"


def _protect(text: str) -> str:
    # Abbreviations first: their trailing dot must be protected before
    # the filename rule below rewrites inner dots (e.g. -> e<PH>g<PH>).
    for abbr in _ABBREVIATIONS:
        pattern = re.compile(r"\b" + re.escape(abbr) + r"\.", re.IGNORECASE)
        text = pattern.sub(lambda m: m.group(0).replace(".", _PLACEHOLDER), text)
    # Decimals and version chains: 3.14, v0.0.7 -> dots protected
    text = re.sub(r"\d+(?:\.\d+)+",
                  lambda m: m.group(0).replace(".", _PLACEHOLDER), text)
    # Dots inside filenames/domains (README.md, usePSLM.github.io):
    # a period flanked by word chars with no space is not a sentence end.
    text = re.sub(r"(?<=\w)\.(?=\w)", _PLACEHOLDER, text)
    return text


def _restore(text: str) -> str:
    return text.replace(_PLACEHOLDER, ".")


def split_sentences(text: str) -> list:
    """Split text into sentences (English + Chinese punctuation, newlines)."""
    protected = _protect(text)
    parts = re.findall(r"[^.!?。！？\n]+(?:[.!?。！？]+|$)", protected,
                       flags=re.MULTILINE)
    sentences = []
    for part in parts:
        s = _restore(part).strip()
        if s:
            sentences.append(s)
    return sentences


# ---------------------------------------------------------------------------
# Skip rules
# ---------------------------------------------------------------------------

_GREETING_PATTERNS = [
    r"^謝謝", r"^感謝", r"^你好", r"^您好", r"^好的[，。!！]?$",
    r"^沒問題", r"^不客氣", r"樂意幫忙", r"很高興",
    r"^thank", r"^thanks", r"^hello\b", r"^hi\b", r"^great question",
    r"^glad", r"^sure[,.!]?$", r"^of course[,.!]?$",
]
_IMPERATIVE_PREFIXES = ("請", "幫我", "麻煩", "記得", "please", "kindly")


def _is_question(s: str) -> bool:
    return s.rstrip().endswith(("?", "？"))


def _is_greeting(s: str) -> bool:
    low = s.lower()
    return any(re.search(p, low) for p in _GREETING_PATTERNS)


def _is_imperative(s: str) -> bool:
    low = s.lower().lstrip()
    return low.startswith(_IMPERATIVE_PREFIXES)


def _too_short(s: str) -> bool:
    if len(s) < 8:
        return True
    english_words = re.findall(r"[A-Za-z]+", s)
    cjk_chars = re.findall(r"[\u4e00-\u9fff]", s)
    if len(cjk_chars) < 3 and len(english_words) < 3:
        return True
    return False


# ---------------------------------------------------------------------------
# Claim-worthiness signals
# ---------------------------------------------------------------------------

_NUMERIC_RE = re.compile(
    r"\d|百分之|[%％]|\$|NT\$|美元|歐元|元|公尺|公里|公斤|°C|°F|倍"
)
_COMPARISON_WORDS = [
    "更", "比", "最高", "最大", "最小", "第一", "唯一", "最",
    "more", "less", "than", "only", "never", "always",
    "所有", "沒有任何", "largest", "biggest", "fastest", "first",
]
_CAUSAL_WORDS = [
    "因為", "所以", "導致", "造成", "由於", "因此",
    "because", "therefore", "causes", "caused", "leads to", "due to",
]
_COPULA_WORDS = [
    "是", "為", "位於", "成立於", "屬於", "位於",
    " is ", " are ", " was ", " were ", "founded", "located",
]
_PROPER_NOUN_RE = re.compile(r"\b[A-Z][a-z]+(?:\s+[A-Z][a-z]+)+\b")
_QUOTED_RE = re.compile(r"《[^》]+》|「[^」]+」")
_YEAR_RE = re.compile(r"\b(1[5-9]\d\d|20\d\d)\b")


def _contains_any(s: str, words) -> bool:
    low = s.lower()
    for w in words:
        wl = w.lower()
        if wl.isascii() and wl.replace(" ", "").isalpha():
            # Word-boundary match so "may" does not fire inside "maybe".
            if re.search(r"\b" + re.escape(wl.strip()) + r"\b", low):
                return True
        elif wl in low:
            return True
    return False


def worthiness(s: str):
    """Return (accepted, signals_dict)."""
    signals = {
        "numeric": bool(_NUMERIC_RE.search(s)),
        "comparison": _contains_any(s, _COMPARISON_WORDS),
        "causal": _contains_any(s, _CAUSAL_WORDS),
        "copula": _contains_any(s, _COPULA_WORDS),
        "proper_noun": bool(
            _PROPER_NOUN_RE.search(s) or _QUOTED_RE.search(s) or _YEAR_RE.search(s)
        ),
    }
    strong = signals["numeric"] or signals["comparison"] or signals["causal"] \
        or signals["proper_noun"]
    accepted = strong or (signals["copula"] and len(s) >= 8)
    return accepted, signals


# ---------------------------------------------------------------------------
# Claim type & due date
# ---------------------------------------------------------------------------

_PREDICTION_WORDS = [
    "將會", "將在", "會在", "預計", "預測", "預期", "即將",
    "明天", "後天", "下週", "下星期", "下個月", "明年", "未來",
    "will", "shall", "next week", "next month", "next year", "tomorrow",
]
_DATE_PATTERNS = [
    re.compile(r"\d{4}[-/]\d{1,2}[-/]\d{1,2}"),
    re.compile(r"\d{4}\s*年\s*\d{1,2}\s*月\s*\d{1,2}\s*日"),
    re.compile(r"\d{1,2}\s*月\s*\d{1,2}\s*日"),
    re.compile(r"\d{4}\s*年"),
    re.compile(
        r"\b(January|February|March|April|May|June|July|August|September|"
        r"October|November|December)\s+\d{1,2},?\s+\d{4}\b"
    ),
]


def classify(s: str, signals=None) -> str:
    if signals is None:
        _, signals = worthiness(s)
    low = s.lower()
    if _contains_any(s, _PREDICTION_WORDS) or re.search(r"\bby\s+20\d\d\b", low):
        return "prediction"
    if any(p.search(s) for p in _DATE_PATTERNS):
        return "date"
    if signals["numeric"]:
        return "numeric"
    if signals["comparison"]:
        return "comparison"
    if signals["causal"]:
        return "causal"
    return "fact"


def parse_due_date(s: str, created: date):
    """Best-effort due date for prediction claims. Returns ISO str or None."""
    m = re.search(r"(\d{4})[-/](\d{1,2})[-/](\d{1,2})", s)
    if m:
        return date(int(m.group(1)), int(m.group(2)), int(m.group(3))).isoformat()
    m = re.search(r"(\d{4})\s*年\s*(\d{1,2})\s*月\s*(\d{1,2})\s*日", s)
    if m:
        return date(int(m.group(1)), int(m.group(2)), int(m.group(3))).isoformat()
    m = re.search(r"(\d{1,2})\s*月\s*(\d{1,2})\s*日", s)
    if m:
        return date(created.year, int(m.group(1)), int(m.group(2))).isoformat()
    m = re.search(r"\bby\s+(20\d\d)\b", s.lower())
    if m:
        return date(int(m.group(1)), 12, 31).isoformat()
    m = re.search(r"(20\d\d)\s*年", s)
    if m:
        return date(int(m.group(1)), 12, 31).isoformat()
    if "明天" in s or "tomorrow" in s.lower():
        return (created + timedelta(days=1)).isoformat()
    if "後天" in s:
        return (created + timedelta(days=2)).isoformat()
    if "下週" in s or "下星期" in s or "next week" in s.lower():
        return (created + timedelta(days=7)).isoformat()
    if "下個月" in s or "next month" in s.lower():
        return (created + timedelta(days=30)).isoformat()
    if "明年" in s or "next year" in s.lower():
        return date(created.year + 1, 12, 31).isoformat()
    return None


# ---------------------------------------------------------------------------
# Confidence reading (hedge lexicon)
# ---------------------------------------------------------------------------

_CERTAIN_WORDS = [
    "一定", "絕對", "肯定", "必然", "絕不", "從不", "永遠", "所有",
    "沒有任何", "不可能",
    "definitely", "certainly", "undoubtedly", "guaranteed", "never",
    "always", "impossible",
]
_ASSERTIVE_WORDS = ["事實上", "顯然", "in fact", "clearly", "indeed"]
_LIKELY_WORDS = [
    "很可能", "大概", "應該是", "多半", "probably", "likely",
    "most likely", "almost certainly",
]
_POSSIBLE_WORDS = ["可能", "或許", "might", "may", "could", "possibly"]
_SPECULATIVE_WORDS = ["也許", "說不定", "猜測", "perhaps", "maybe", "i guess"]


def read_confidence(s: str):
    """Return (confidence_float, label). Strongest signal wins."""
    # Guards: 不一定 means uncertain, 不可能 means certain-negative.
    not_certain = "不一定" in s
    masked = s.replace("不一定", "").replace("不可能", "")
    if _contains_any(masked, _CERTAIN_WORDS) or "不可能" in s:
        return 0.95, "certain"
    if _contains_any(s, _ASSERTIVE_WORDS):
        return 0.85, "assertive"
    if _contains_any(s, _LIKELY_WORDS):
        return 0.75, "likely"
    if not_certain or _contains_any(s, _POSSIBLE_WORDS):
        return 0.55, "possible"
    if _contains_any(s, _SPECULATIVE_WORDS):
        return 0.35, "speculative"
    return 0.85, "assertive"


def label_for_confidence(value: float) -> str:
    if value >= 0.95:
        return "certain"
    if value >= 0.80:
        return "assertive"
    if value >= 0.65:
        return "likely"
    if value >= 0.45:
        return "possible"
    return "speculative"


# ---------------------------------------------------------------------------
# Main entry
# ---------------------------------------------------------------------------

def extract_claims(text: str, created_at: str = None) -> list:
    """Extract claim dicts from raw AI answer text."""
    if created_at:
        created = datetime.fromisoformat(created_at).date()
    else:
        created = date.today()
    claims = []
    for sentence in split_sentences(text):
        s = sentence.strip()
        if s.startswith("#"):  # markdown heading, not a claim
            continue
        if _is_question(s) or _too_short(s) or _is_greeting(s):
            continue
        accepted, signals = worthiness(s)
        if _is_imperative(s) and not (
            signals["numeric"] or signals["proper_noun"]
        ):
            continue
        if not accepted:
            continue
        ctype = classify(s, signals)
        confidence, label = read_confidence(s)
        due = parse_due_date(s, created) if ctype == "prediction" else None
        claims.append({
            "text": s,
            "confidence": confidence,
            "confidence_label": label,
            "claim_type": ctype,
            "due_date": due,
        })
    return claims
