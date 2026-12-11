"""Structured JSON logging and OpenTelemetry tracing for ShopBench."""

from shopbench.observability.logging import (
    StructuredJsonFormatter,
    get_logger,
    log_structured_event,
)
from shopbench.observability.tracing import (
    configure_tracing,
    current_trace_id_hex,
    get_tracer,
    traced_span,
)

__all__ = [
    "StructuredJsonFormatter",
    "configure_tracing",
    "current_trace_id_hex",
    "get_logger",
    "get_tracer",
    "log_structured_event",
    "traced_span",
]
