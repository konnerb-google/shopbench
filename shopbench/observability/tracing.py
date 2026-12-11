"""OpenTelemetry distributed tracing setup for ShopBench (Pillar 4, Criterion 15).

Provides:
- Idempotent `TracerProvider` initialization with optional OTLP HTTP exporter
  (`OTEL_EXPORTER_OTLP_ENDPOINT`) and Google Cloud Trace exporter (`ENABLE_CLOUD_TRACE=true`).
- In-memory span inspection hook for deterministic unit testing.
- `traced_span` context manager that automatically scrubs PII from span attributes.
"""

from __future__ import annotations

from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from typing import Any

from opentelemetry import trace
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor, SimpleSpanProcessor, SpanExporter

from shopbench.config.settings import get_settings
from shopbench.security.pii_redactor import redact_pii_in_text, redact_pii_in_value

_TRACING_INITIALIZED = False


def configure_tracing(
    *,
    extra_exporter: SpanExporter | None = None,
    force_reconfigure: bool = False,
) -> TracerProvider:
    """Configure OpenTelemetry tracing for ShopBench.

    Respects an already-installed SDK `TracerProvider` (e.g., from `adk web --trace_to_cloud`)
    unless `force_reconfigure=True` is passed in tests.
    """
    global _TRACING_INITIALIZED
    existing = trace.get_tracer_provider()
    if _TRACING_INITIALIZED and not force_reconfigure and isinstance(existing, TracerProvider):
        if extra_exporter is not None:
            existing.add_span_processor(SimpleSpanProcessor(extra_exporter))
        return existing

    settings = get_settings()
    if isinstance(existing, TracerProvider):
        provider = existing
    else:
        resource = Resource.create(
            {
                "service.name": settings.app_name,
                "service.version": "1.0.0",
                "deployment.environment": settings.environment,
            }
        )
        provider = TracerProvider(resource=resource)
        trace.set_tracer_provider(provider)

    if extra_exporter is not None:
        provider.add_span_processor(SimpleSpanProcessor(extra_exporter))

    if settings.otel_exporter_otlp_endpoint:
        from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter

        endpoint = settings.otel_exporter_otlp_endpoint.rstrip("/")
        if not endpoint.endswith("/v1/traces"):
            endpoint = f"{endpoint}/v1/traces"
        provider.add_span_processor(BatchSpanProcessor(OTLPSpanExporter(endpoint=endpoint)))

    if settings.enable_cloud_trace:
        try:
            from opentelemetry.exporter.cloud_trace import CloudTraceSpanExporter

            project_id = settings.resolved_gcp_project()
            exporter = (
                CloudTraceSpanExporter(project_id=project_id)
                if project_id
                else CloudTraceSpanExporter()
            )
            provider.add_span_processor(BatchSpanProcessor(exporter))
        except ImportError:
            # Optional cloud extra not installed locally; OTLP / ADK `--trace_to_cloud` still works.
            pass

    _TRACING_INITIALIZED = True
    return provider


def get_tracer(instrumenting_module_name: str = "shopbench") -> trace.Tracer:
    """Return an OpenTelemetry tracer, ensuring provider setup has run."""
    configure_tracing()
    return trace.get_tracer(instrumenting_module_name, "1.0.0")


def current_trace_id_hex() -> str | None:
    """Return the active 32-character hex OpenTelemetry trace_id, if recording."""
    span = trace.get_current_span()
    ctx = span.get_span_context() if span else None
    if ctx and ctx.is_valid and ctx.trace_id:
        return f"{ctx.trace_id:032x}"
    return None


@contextmanager
def traced_span(
    span_name: str,
    attributes: Mapping[str, Any] | None = None,
) -> Iterator[trace.Span]:
    """Create a custom OpenTelemetry span with PII-scrubbed attributes."""
    tracer = get_tracer("shopbench")
    with tracer.start_as_current_span(span_name) as span:
        if attributes:
            for key, raw_val in attributes.items():
                clean_key = redact_pii_in_text(str(key))
                sanitized = redact_pii_in_value(raw_val)
                if isinstance(sanitized, (bool, int, float, str)):
                    span.set_attribute(clean_key, sanitized)
                elif sanitized is not None:
                    span.set_attribute(clean_key, redact_pii_in_text(str(sanitized)))
        yield span
