"""PII redaction and inclusive-language guardrails for hiring compliance."""

import re

_EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
_PHONE_RE = re.compile(
    r"(?<!\w)(?:\+?\d{1,3}[\s.-]?)?(?:\(?\d{3}\)?[\s.-]?\d{3}[\s.-]?\d{4}|\d{10})(?!\w)"
)
_URL_RE = re.compile(r"https?://\S+|www\.\S+", re.IGNORECASE)
_DEMOGRAPHIC_LINE_RE = re.compile(
    r"^\s*(?:gender|sex|age|dob|date of birth|marital status|nationality|religion|ethnicity)\s*[:\-].*$",
    re.IGNORECASE | re.MULTILINE,
)

_BIASED_TERMS = (
    "rockstar",
    "ninja",
    "guru",
    "young and energetic",
    "digital native",
    "manpower",
    "guys",
)


def redact_pii(text: str, candidate_name: str = "") -> str:
    """Mask personal identifiers from resume text before AI screening."""
    redacted = _EMAIL_RE.sub("[REDACTED_EMAIL]", text)
    redacted = _PHONE_RE.sub("[REDACTED_PHONE]", redacted)
    redacted = _URL_RE.sub("[REDACTED_URL]", redacted)
    redacted = _DEMOGRAPHIC_LINE_RE.sub("[REDACTED_DEMOGRAPHIC]", redacted)

    if candidate_name.strip():
        parts = [p.strip() for p in re.split(r"\s+", candidate_name.strip()) if len(p.strip()) >= 2]
        for part in parts:
            redacted = re.sub(rf"\b{re.escape(part)}\b", "[REDACTED_NAME]", redacted, flags=re.IGNORECASE)

    return redacted


def detect_biased_jd_terms(text: str) -> list[str]:
    """Return any potentially exclusionary/non-inclusive JD phrases found."""
    lowered = text.lower()
    return [term for term in _BIASED_TERMS if re.search(rf"\b{re.escape(term)}\b", lowered)]
