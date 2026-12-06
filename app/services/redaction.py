"""Best-effort scrubbing of credentials from free text before it reaches prompts or logs.

This is a safety net, not a guarantee: the API also tells users never to put
passwords in notes.
"""

import re
from typing import Any

REDACTED = "[REDACTED]"

_PATTERNS: tuple[re.Pattern[str], ...] = (
    # key: value / key=value for credential-ish keys
    re.compile(
        r"(?i)\b(pass(word|wd|code)?|pwd|pin|secret|token|api[_ -]?key|otp|cvv|cvc)"
        r"(\s*(is|:|=)\s*)\S+"
    ),
    # Card-number-like digit runs (13-19 digits, optional spaces/dashes)
    re.compile(r"\b(?:\d[ -]?){12,18}\d\b"),
    # Long opaque tokens (JWTs, API keys, bearer tokens)
    re.compile(r"\b(?:sk|pk|ghp|xox[bap])[-_][A-Za-z0-9_\-]{10,}\b"),
    re.compile(r"\beyJ[A-Za-z0-9_\-]+\.[A-Za-z0-9_\-]+\.[A-Za-z0-9_\-]+\b"),
    re.compile(r"(?i)\bbearer\s+[A-Za-z0-9._\-]{16,}"),
)


def _redact_match(match: re.Match[str]) -> str:
    # Keep the key name for credential assignments so the text stays readable.
    if match.re is _PATTERNS[0]:
        return f"{match.group(1)}{match.group(3)}{REDACTED}"
    return REDACTED


def redact_text(text: str) -> str:
    for pattern in _PATTERNS:
        text = pattern.sub(_redact_match, text)
    return text


def redact(value: Any) -> Any:
    """Recursively redact strings inside JSON-like structures."""
    if isinstance(value, str):
        return redact_text(value)
    if isinstance(value, dict):
        return {k: redact(v) for k, v in value.items()}
    if isinstance(value, list):
        return [redact(v) for v in value]
    return value
