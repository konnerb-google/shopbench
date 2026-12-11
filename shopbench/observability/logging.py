"""Structured JSON logging with mandatory PII scrubbing (Pillar 4, Criterion 13).

Every log line emitted by ShopBench is single-line JSON with consistent fields:
`timestamp`, `severity`, `event`, `session_id`, `invocation_id`, `agent_name`,
`tool_name`, `trace_id`, `latency_ms`, and `payload`.

Zero bare `print()` statements are used anywhere in `shopbench/`.
"""

from __future__ import annotations

import json
import logging
import sys
from datetime import UTC, datetime
from typing import Any

from shopbench.config.settings import get_settings
from shopbench.observability.tracing import current_trace_id_hex
from shopbench.security.pii_redactor import redact_pii_in_text, redact_pii_in_value


class StructuredJsonFormatter(logging.Formatter):
    """Formats standard Python LogRecords into Cloud Logging-compatible JSON lines."""

    def format(self, record: logging.LogRecord) -> str:
        raw_payload = getattr(record, "structured_payload", None)
        sanitized_payload = redact_pii_in_value(raw_payload) if raw_payload is not None else {}

        trace_id = getattr(record, "trace_id", None) or current_trace_id_hex()
        entry: dict[str, Any] = {
            "timestamp": datetime.now(UTC).isoformat(),
            "severity": record.levelname,
            "logger": record.name,
            "event": redact_pii_in_text(str(getattr(record, "event", record.getMessage()))),
            "message": redact_pii_in_text(record.getMessage()),
            "session_id": getattr(record, "session_id", None),
            "invocation_id": getattr(record, "invocation_id", None),
            "agent_name": getattr(record, "agent_name", None),
            "tool_name": getattr(record, "tool_name", None),
            "trace_id": trace_id,
            "latency_ms": getattr(record, "latency_ms", None),
            "payload": sanitized_payload,
        }
        if record.exc_info:
            entry["exception"] = redact_pii_in_text(self.formatException(record.exc_info))
        return json.dumps(entry, default=str, ensure_ascii=False)


def get_logger(name: str = "shopbench") -> logging.Logger:
    """Return a structured JSON logger configured for `shopbench`."""
    root_shop_logger = logging.getLogger("shopbench")
    if not root_shop_logger.handlers:
        handler = logging.StreamHandler(stream=sys.stderr)
        handler.setFormatter(StructuredJsonFormatter())
        root_shop_logger.addHandler(handler)
        level_name = get_settings().log_level.upper()
        root_shop_logger.setLevel(getattr(logging, level_name, logging.INFO))
        root_shop_logger.propagate = False
    return logging.getLogger(name)


def log_structured_event(
    logger: logging.Logger,
    event: str,
    *,
    severity: str = "INFO",
    message: str | None = None,
    session_id: str | None = None,
    invocation_id: str | None = None,
    agent_name: str | None = None,
    tool_name: str | None = None,
    trace_id: str | None = None,
    latency_ms: float | None = None,
    payload: dict[str, Any] | None = None,
) -> None:
    """Emit a PII-redacted structured JSON log record with full correlation context."""
    level = getattr(logging, severity.upper(), logging.INFO)
    extra = {
        "event": event,
        "session_id": redact_pii_in_text(session_id) if session_id else None,
        "invocation_id": redact_pii_in_text(invocation_id) if invocation_id else None,
        "agent_name": agent_name,
        "tool_name": tool_name,
        "trace_id": trace_id or current_trace_id_hex(),
        "latency_ms": round(latency_ms, 3) if latency_ms is not None else None,
        "structured_payload": redact_pii_in_value(payload or {}),
    }
    logger.log(level, message or event, extra=extra)
