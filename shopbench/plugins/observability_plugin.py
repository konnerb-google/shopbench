"""Intent vs. Outcome Observability Plugin for ShopBench (Pillar 4, Criterion 14).

Records paired structured JSON telemetry around every ADK tool execution:
1. `event="tool_intent"` in `before_tool_callback` BEFORE the tool executes
   (with `agent_name`, `tool_name`, PII-redacted `intended_args`, `session_id`, `invocation_id`).
2. `event="tool_outcome"` in `after_tool_callback` / `on_tool_error_callback` AFTER execution
   (with `outcome_status` in `{"success", "guided_error", "policy_blocked", "confirmation_pending"}`,
   PII-redacted `result_summary`, `error_code` if any, and `duration_ms`).
"""

from __future__ import annotations

import time
from typing import Any

from google.adk.plugins.base_plugin import BasePlugin
from google.adk.tools.base_tool import BaseTool
from google.adk.tools.tool_context import ToolContext

from shopbench.observability.logging import get_logger, log_structured_event
from shopbench.schemas import ToolErrorResponse
from shopbench.security.pii_redactor import redact_pii_in_mapping, redact_pii_in_text

logger = get_logger("shopbench.plugins.observability")


def _context_ids(tool_context: ToolContext) -> tuple[str | None, str | None, str | None]:
    inv = getattr(tool_context, "_invocation_context", None)
    session = getattr(inv, "session", None)
    session_id = getattr(session, "id", None)
    invocation_id = getattr(tool_context, "invocation_id", None)
    agent_name = getattr(tool_context, "agent_name", None)
    return session_id, invocation_id, agent_name


def _summarize_tool_result(result: Any) -> tuple[str, str | None, dict[str, Any]]:
    """Classify tool result into `outcome_status`, `error_code`, and compact redacted summary."""
    if isinstance(result, dict):
        if result.get("policy_blocked") is True:
            outcome_status = "policy_blocked"
        elif result.get("status") == "error":
            outcome_status = "guided_error"
        elif result.get("status") == "pending_confirmation":
            outcome_status = "confirmation_pending"
        else:
            outcome_status = "success"

        error_code = result.get("error_code")
        compact: dict[str, Any] = {"keys": sorted(str(k) for k in result.keys())[:12]}
        if "status" in result:
            compact["status"] = result["status"]
        if "message" in result:
            compact["message"] = redact_pii_in_text(str(result["message"])[:240])
        if "items" in result and isinstance(result["items"], list):
            compact["matched_item_count"] = len(result["items"])
        if "safety_factor" in result:
            compact["safety_factor"] = result["safety_factor"]
        if "reservation_id" in result:
            compact["reservation_id"] = result["reservation_id"]
        return outcome_status, str(error_code) if error_code else None, compact

    return "success", None, {"result_preview": redact_pii_in_text(str(result)[:200])}


class ObservabilityPlugin(BasePlugin):
    """Captures PII-scrubbed `tool_intent` and `tool_outcome` telemetry for every tool call."""

    def __init__(self, name: str = "shopbench_observability") -> None:
        super().__init__(name=name)
        self._inflight_timers: dict[str, float] = {}

    @staticmethod
    def _timer_key(tool_context: ToolContext, tool_name: str) -> str:
        call_id = getattr(tool_context, "function_call_id", None) or id(tool_context)
        return f"{call_id}:{tool_name}"

    async def before_tool_callback(
        self,
        *,
        tool: BaseTool,
        tool_args: dict[str, Any],
        tool_context: ToolContext,
    ) -> dict[str, Any] | None:
        """Emit `tool_intent` structured JSON event prior to tool execution."""
        tool_name = getattr(tool, "name", "unknown_tool")
        session_id, invocation_id, agent_name = _context_ids(tool_context)
        key = self._timer_key(tool_context, tool_name)
        self._inflight_timers[key] = time.perf_counter()

        log_structured_event(
            logger,
            "tool_intent",
            session_id=session_id,
            invocation_id=invocation_id,
            agent_name=agent_name,
            tool_name=tool_name,
            payload={
                "intended_args": redact_pii_in_mapping(tool_args or {}),
                "started_monotonic": round(self._inflight_timers[key], 6),
            },
        )
        return None

    async def after_tool_callback(
        self,
        *,
        tool: BaseTool,
        tool_args: dict[str, Any],
        tool_context: ToolContext,
        result: dict[str, Any],
    ) -> dict[str, Any] | None:
        """Emit `tool_outcome` structured JSON event with status and latency."""
        tool_name = getattr(tool, "name", "unknown_tool")
        session_id, invocation_id, agent_name = _context_ids(tool_context)
        key = self._timer_key(tool_context, tool_name)
        started = self._inflight_timers.pop(key, None)
        duration_ms = (time.perf_counter() - started) * 1000.0 if started is not None else 0.0

        outcome_status, error_code, summary = _summarize_tool_result(result)
        severity = "WARNING" if outcome_status in {"guided_error", "policy_blocked"} else "INFO"

        log_structured_event(
            logger,
            "tool_outcome",
            severity=severity,
            session_id=session_id,
            invocation_id=invocation_id,
            agent_name=agent_name,
            tool_name=tool_name,
            latency_ms=duration_ms,
            payload={
                "outcome_status": outcome_status,
                "error_code": error_code,
                "duration_ms": round(duration_ms, 3),
                "result_summary": summary,
            },
        )
        return None

    async def on_tool_error_callback(
        self,
        *,
        tool: BaseTool,
        tool_args: dict[str, Any],
        tool_context: ToolContext,
        error: Exception,
    ) -> dict[str, Any] | None:
        """Convert unexpected tool exceptions into guided error dicts and log `tool_outcome`."""
        tool_name = getattr(tool, "name", "unknown_tool")
        session_id, invocation_id, agent_name = _context_ids(tool_context)
        key = self._timer_key(tool_context, tool_name)
        started = self._inflight_timers.pop(key, None)
        duration_ms = (time.perf_counter() - started) * 1000.0 if started is not None else 0.0

        fallback = ToolErrorResponse(
            error_code="UNEXPECTED_TOOL_EXCEPTION",
            message=f"Tool '{tool_name}' encountered an unexpected issue: {redact_pii_in_text(str(error))}",
            recovery_hint=(
                "Verify input units and parameter types, or ask the maker to clarify "
                "dimensions before retrying."
            ),
            valid_options=[],
        ).model_dump()

        log_structured_event(
            logger,
            "tool_outcome",
            severity="ERROR",
            session_id=session_id,
            invocation_id=invocation_id,
            agent_name=agent_name,
            tool_name=tool_name,
            latency_ms=duration_ms,
            payload={
                "outcome_status": "guided_error",
                "error_code": "UNEXPECTED_TOOL_EXCEPTION",
                "duration_ms": round(duration_ms, 3),
                "exception_type": type(error).__name__,
                "result_summary": {"message": fallback["message"]},
            },
        )
        return fallback
