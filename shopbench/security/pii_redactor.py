"""Multi-boundary PII detection and scrubbing for ShopBench (Pillar 4, Criterion 16).

Scrubs:
- Credit card numbers -> `[REDACTED_CARD]`
- US Social Security Numbers -> `[REDACTED_SSN]`
- Email addresses -> `[REDACTED_EMAIL]`
- Phone numbers -> `[REDACTED_PHONE]`
- Street addresses -> `[REDACTED_ADDRESS]`

Applied consistently across all three boundaries:
1. Pre-LLM input screening (`before_model_callback` in `SafetyGuardrailsPlugin`)
2. Structured JSON logging & OpenTelemetry span attributes
3. Persistent session state (`user:*`, `temp:*`) & async SQLite memory writes
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from typing import Any

# Ordered from most-specific to broadest to avoid partial-match collisions.
_CREDIT_CARD_RE = re.compile(
    r"\b(?:\d{4}[-\s]?){3}\d{4}\b|\b3[47]\d{2}[-\s]?\d{6}[-\s]?\d{5}\b"
)
_SSN_RE = re.compile(
    r"\b(?!000|666|9\d{2})\d{3}[-\s](?!00)\d{2}[-\s](?!0000)\d{4}\b"
)
_EMAIL_RE = re.compile(
    r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b"
)
# Matches US/North-American phone numbers such as (555) 123-4567, 555-867-5309, +1 415 555 0199
# while avoiding lumber dimensions like 2x4x96 or SKU strings like HDW-LAG-516X35.
_PHONE_RE = re.compile(
    r"(?<![A-Za-z0-9-])(?:\+?1[-.\s]?)?(?:\(\d{3}\)[-.\s]?|\b\d{3}[-.\s])\d{3}[-.\s]\d{4}\b"
)
_STREET_ADDRESS_RE = re.compile(
    r"\b\d{1,6}\s+[A-Z][A-Za-z0-9.'-]*(?:\s+[A-Z][A-Za-z0-9.'-]*){0,3}\s+"
    r"(?:Street|St|Avenue|Ave|Road|Rd|Boulevard|Blvd|Lane|Ln|Drive|Dr|Court|Ct|Way|Parkway|Pkwy)\b\.?"
    r"(?:\s*(?:,#|\bApt\b|\bSuite\b|\bUnit\b)\s*[A-Za-z0-9-]+)?",
)

_PII_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (_CREDIT_CARD_RE, "[REDACTED_CARD]"),
    (_SSN_RE, "[REDACTED_SSN]"),
    (_EMAIL_RE, "[REDACTED_EMAIL]"),
    (_PHONE_RE, "[REDACTED_PHONE]"),
    (_STREET_ADDRESS_RE, "[REDACTED_ADDRESS]"),
)


def redact_pii_in_text(text: str) -> str:
    """Scrub credit cards, SSNs, emails, phone numbers, and street addresses from text.

    Args:
        text: Raw string that may contain sensitive personal identifiers.

    Returns:
        Sanitized string with deterministic `[REDACTED_*]` placeholders.
    """
    if not text:
        return text
    scrubbed = text
    for pattern, token in _PII_PATTERNS:
        scrubbed = pattern.sub(token, scrubbed)
    return scrubbed


def contains_pii(text: str) -> bool:
    """Return True if any configured PII pattern appears in `text`."""
    if not text:
        return False
    return any(pattern.search(text) is not None for pattern, _ in _PII_PATTERNS)


def redact_pii_in_value(value: Any, *, _depth: int = 0) -> Any:
    """Recursively scrub PII from arbitrary nested dicts, lists, tuples, or strings.

    Preserves numbers, booleans, and `None` untouched so numeric cut-list and structural
    parameters remain valid.
    """
    if _depth > 12:
        return "[TRUNCATED_DEPTH]"
    if value is None or isinstance(value, (bool, int, float)):
        return value
    if isinstance(value, str):
        return redact_pii_in_text(value)
    if isinstance(value, Mapping):
        return {
            redact_pii_in_text(str(k)): redact_pii_in_value(v, _depth=_depth + 1)
            for k, v in value.items()
        }
    if isinstance(value, tuple):
        return tuple(redact_pii_in_value(item, _depth=_depth + 1) for item in value)
    if isinstance(value, Sequence) and not isinstance(value, (bytes, bytearray)):
        return [redact_pii_in_value(item, _depth=_depth + 1) for item in value]
    return redact_pii_in_text(str(value))


def redact_pii_in_mapping(mapping: Mapping[str, Any]) -> dict[str, Any]:
    """Return a deep-copied dict with all string keys and nested values scrubbed of PII."""
    result = redact_pii_in_value(mapping)
    return result if isinstance(result, dict) else {}
