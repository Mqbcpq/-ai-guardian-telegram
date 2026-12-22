"""Small, conservative helpers for AI Guardian's optional safety features.

Heuristic results are signals for review, never proof of wrongdoing.
"""
import re
import time
import hashlib
import unicodedata
from collections import defaultdict, deque
from urllib.parse import urlparse

# Process-local caches are intentionally bounded. A persistent shared store is needed
# before enabling multiple replicas.
_recent_text = defaultdict(lambda: deque(maxlen=8))
_recent_activity = defaultdict(deque)
_recent_fingerprints = defaultdict(lambda: deque(maxlen=20))

_TRANSLIT = str.maketrans({
    "۰":"0","۱":"1","۲":"2","۳":"3","۴":"4","۵":"5","۶":"6","۷":"7","۸":"8","۹":"9",
    "ي":"ی","ك":"ک","ۀ":"ه","ة":"ه","أ":"ا","إ":"ا","ؤ":"و","ئ":"ی",
})

def normalize_text(value: str) -> str:
    value = unicodedata.normalize("NFKC", value or "").translate(_TRANSLIT).casefold()\n    value = "".join(ch for ch in value if not unicodedata.category(ch).startswith("M"))
    # Common spacing and punctuation normalization; do not pretend this is full Finglish translation.
    value = re.sub(r"[\u200c\u200f\u202a-\u202e]", " ", value)
    value = re.sub(r"[^\w\s:/.-]", " ", value)
    return re.sub(r"\s+", " ", value).strip()

def finglish_hint(value: str) -> bool:
    """Detect likely Latin-script Persian text; only a hint, not a translator."""
    words = re.findall(r"[a-z]+", (value or "").casefold())
    markers = {"salam", "chetori", "khubi", "merci", "khoob", "kheili", "lotfan",
               "mamnoon", "farsi", "dari", "baba", "chera", "chi", "khodafez"}
    return bool(words) and sum(w in markers for w in words) >= 1

def link_risk(value: str) -> list[str]:
    """Return review reasons for URLs; this is not a live reputation lookup."""
    reasons = []
    for raw in re.findall(r"https?://[^\s<>]+|www\.[^\s<>]+", value or "", re.I):
        url = raw if "://" in raw else "http://" + raw
        try:
            host = (urlparse(url).hostname or "").casefold().rstrip(".")
        except Exception:
            reasons.append("malformed_url")
            continue
        if not host or "." not in host:
            reasons.append("malformed_url")
        if host.startswith("xn--") or ".xn--" in host:
            reasons.append("internationalized_domain_review")
        if host.count(".") >= 4:
            reasons.append("unusually_deep_subdomain")
        if re.search(r"(^|\.)(bit\.ly|tinyurl\.com|t\.co|is\.gd|cutt\.ly)$", host):
            reasons.append("shortened_url")
        if re.search(r"(^|\.)(zip|mov|click|top|work)$", host):
            reasons.append("higher_caution_tld")
    return sorted(set(reasons))

def duplicate_fingerprint(chat_id: int, text: str) -> tuple[str, bool]:
    normalized = normalize_text(text)
    digest = hashlib.sha256(normalized.encode("utf-8")).hexdigest()
    bucket = _recent_fingerprints[str(chat_id)]
    duplicate = digest in bucket
    bucket.append(digest)
    return digest, duplicate

def remember_context(chat_id: int, user_id: int, text: str) -> str:
    key = (str(chat_id), str(user_id))
    history = _recent_text[key]
    context = "\n".join(list(history)[-5:])
    history.append((text or "")[:500])
    return context

def behavior_burst(chat_id: int, user_id: int, limit: int = 12, window: int = 30) -> bool:
    now = time.monotonic()
    bucket = _recent_activity[(str(chat_id), str(user_id))]
    while bucket and now - bucket[0] > window:
        bucket.popleft()
    bucket.append(now)
    return len(bucket) > limit

def custom_rule_match(text: str, rules: list[str]) -> str | None:
    normalized = normalize_text(text)
    for rule in rules:
        candidate = normalize_text(rule)
        if candidate and candidate in normalized:
            return rule[:100]
    return None

def admin_name_collision(new_name: str, admin_names: set[str]) -> bool:
    candidate = normalize_text(new_name)
    return bool(candidate and candidate in {normalize_text(n) for n in admin_names})

def image_needs_review(message: dict) -> bool:
    """Image detection only. Actual image classification requires a configured vision provider."""
    return bool(message.get("photo") or message.get("document", {}).get("mime_type", "").startswith("image/"))

def quarantine_recommended(category: str, confidence: float) -> bool:
    return category in {"threat", "scam", "suspicious_link"} and confidence >= 0.65
