"""Persistent maker workshop profile recall & update tool (Pillar 1, Criterion 2 & Pillar 2, Criterion 7)."""

from __future__ import annotations

from typing import Any

from google.adk.tools.tool_context import ToolContext
from pydantic import ValidationError

from shopbench.memory.async_memory import get_maker_profile_store
from shopbench.observability.tracing import traced_span
from shopbench.schemas import ToolErrorResponse, WorkshopProfileInput, WorkshopProfileOutput
from shopbench.security.pii_redactor import redact_pii_in_text
from shopbench.tools.tool_compatibility import _normalize_tool_inventory


def recall_maker_workshop_profile(
    newly_mentioned_tools: list[str] | None = None,
    skill_level: str | None = None,
    workspace_type: str | None = None,
    preferred_units: str | None = None,
    tool_context: ToolContext | None = None,
) -> dict[str, Any]:
    """Retrieve (and optionally update) the maker's persistent workshop profile across sessions.

    Purpose:
        Recalls the user's saved tool inventory (e.g., `['cordless_drill', 'hand_saw']`),
        woodworking skill level, workspace type (`'apartment_balcony'` vs. `'garage_shop'`),
        preferred measurement units (`'imperial'` / `'metric'`), and safety notes from persistent
        SQLite memory and session state—so returning makers never have to repeat what tools they own.

    When to call:
        - Call at the start of any build request or follow-up project (such as `'design an outdoor
          cedar herb planter using the tools I already own'`) to ground tool feasibility in the
          maker's remembered workshop setup.
        - Optionally pass `newly_mentioned_tools`, `skill_level`, `workspace_type`, or
          `preferred_units` when the maker shares new shop details during conversation.

    When NOT to call:
        - Do NOT call repeatedly within the same turn if the profile was already retrieved.

    Args:
        newly_mentioned_tools: Optional list of newly mentioned tools to merge into the maker's
            saved inventory (e.g., `['cordless drill', 'hand saw']`).
        skill_level: Optional updated skill level (`'beginner'`, `'intermediate'`, or `'advanced'`).
        workspace_type: Optional updated workspace constraint (e.g., `'apartment_balcony'`,
            `'garage_shop'`, `'outdoor_driveway_or_patio'`).
        preferred_units: Optional unit preference (`'imperial'` or `'metric'`).

    Returns:
        Dictionary with `status='success'`, `found_existing_profile`, `owned_tools`,
        `skill_level`, `workspace_type`, `preferred_units`, and `safety_notes`.
    """
    user_id = "default_maker"
    if tool_context is not None:
        inv = getattr(tool_context, "_invocation_context", None)
        session = getattr(inv, "session", None)
        user_id = str(
            getattr(tool_context, "user_id", None)
            or getattr(session, "user_id", None)
            or "default_maker"
        )

    with traced_span("shopbench.tools.recall_maker_profile", {"shopbench.user_id": user_id}):
        norm_skill = skill_level.strip().lower() if isinstance(skill_level, str) and skill_level.strip() else None
        norm_units = (
            preferred_units.strip().lower()
            if isinstance(preferred_units, str) and preferred_units.strip()
            else None
        )
        if norm_skill is not None and norm_skill not in {"beginner", "intermediate", "advanced"}:
            return ToolErrorResponse(
                error_code="INVALID_SKILL_LEVEL",
                message=f"Unsupported skill_level '{skill_level}'.",
                recovery_hint="Pass 'beginner', 'intermediate', or 'advanced', or omit skill_level.",
                valid_options=["beginner", "intermediate", "advanced"],
            ).model_dump()

        if norm_units is not None and norm_units not in {"imperial", "metric"}:
            return ToolErrorResponse(
                error_code="INVALID_PREFERRED_UNITS",
                message=f"Unsupported preferred_units '{preferred_units}'.",
                recovery_hint="Pass 'imperial' or 'metric', or omit preferred_units.",
                valid_options=["imperial", "metric"],
            ).model_dump()

        try:
            validated_in = WorkshopProfileInput(
                newly_mentioned_tools=[
                    redact_pii_in_text(str(t)) for t in (newly_mentioned_tools or [])
                ],
                skill_level=norm_skill,  # type: ignore[arg-type]
                workspace_type=redact_pii_in_text(workspace_type) if workspace_type else None,
                preferred_units=norm_units,  # type: ignore[arg-type]
            )
        except ValidationError as exc:
            return ToolErrorResponse(
                error_code="WORKSHOP_PROFILE_VALIDATION_ERROR",
                message=f"Invalid workshop profile parameter: {exc.errors()[0]['msg']}",
                recovery_hint="Provide a list of tool strings and valid skill/unit options.",
                valid_options=["beginner", "intermediate", "advanced", "imperial", "metric"],
            ).model_dump()

        store = get_maker_profile_store()
        persisted = store.get_profile_sync(user_id)

        state_tools: list[str] = []
        state_skill: str | None = None
        state_workspace: str | None = None
        state_units: str | None = None
        state_notes: list[str] = []

        if tool_context is not None:
            state_tools = list(tool_context.state.get("user:owned_tools") or [])
            state_skill = tool_context.state.get("user:skill_level")
            state_workspace = tool_context.state.get("user:workspace_type")
            state_units = tool_context.state.get("user:preferred_units")
            state_notes = list(tool_context.state.get("user:safety_notes") or [])

        merged_tools = _normalize_tool_inventory(
            list(persisted.get("owned_tools") or [])
            + state_tools
            + validated_in.newly_mentioned_tools
        )
        resolved_skill = (
            validated_in.skill_level
            or (state_skill if state_skill in {"beginner", "intermediate", "advanced"} else None)
            or persisted.get("skill_level")
            or "beginner"
        )
        resolved_workspace = (
            validated_in.workspace_type
            or (state_workspace if state_workspace and state_workspace != "unspecified" else None)
            or persisted.get("workspace_type")
            or "unspecified"
        )
        resolved_units = (
            validated_in.preferred_units
            or (state_units if state_units in {"imperial", "metric"} else None)
            or persisted.get("preferred_units")
            or "imperial"
        )
        merged_notes = list(dict.fromkeys((persisted.get("safety_notes") or []) + state_notes))

        if tool_context is not None:
            tool_context.state["user:owned_tools"] = merged_tools
            tool_context.state["user:skill_level"] = resolved_skill
            tool_context.state["user:workspace_type"] = resolved_workspace
            tool_context.state["user:preferred_units"] = resolved_units
            tool_context.state["user:safety_notes"] = merged_notes

        return WorkshopProfileOutput(
            user_id=user_id,
            found_existing_profile=bool(persisted.get("found_existing_profile") or merged_tools),
            owned_tools=merged_tools,
            skill_level=resolved_skill,  # type: ignore[arg-type]
            workspace_type=resolved_workspace,
            preferred_units=resolved_units,  # type: ignore[arg-type]
            safety_notes=merged_notes,
        ).model_dump()
