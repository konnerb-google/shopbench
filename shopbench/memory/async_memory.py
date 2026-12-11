"""Non-blocking asynchronous maker memory extraction & SQLite persistence (Pillar 2, Criterion 8).

Implements:
1. `MakerProfileStore`: Durable SQLite store (`data/shopbench_maker_memory.db`) keyed by `user_id`
   holding owned tools, skill level, workspace constraints, preferred units, and finish safety notes.
2. `initialize_session_state_callback`: Hydrates missing `user:*` and `temp:*` session keys at turn
   start from `MakerProfileStore` so new sessions automatically inherit saved workshop profiles.
3. `schedule_async_memory_consolidation`: Async `after_agent_callback` that spawns a non-blocking
   background coroutine via `asyncio.create_task` to extract newly mentioned maker preferences,
   scrub PII (Boundary 3), and persist them without adding latency to the user's response.
"""

from __future__ import annotations

import asyncio
import json
import re
import sqlite3
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import aiosqlite
from google.adk.agents.callback_context import CallbackContext
from google.genai import types as genai_types

from shopbench.config.settings import get_settings
from shopbench.memory.session_store import DEFAULT_SESSION_STATE
from shopbench.observability.logging import get_logger, log_structured_event
from shopbench.observability.tracing import traced_span
from shopbench.security.pii_redactor import redact_pii_in_text, redact_pii_in_value

logger = get_logger("shopbench.memory.async_memory")

# Track background tasks so graceful shutdown and unit tests can await completion deterministically.
_PENDING_MEMORY_TASKS: set[asyncio.Task[None]] = set()

KNOWN_TOOL_ALIASES: dict[str, tuple[str, ...]] = {
    "cordless_drill": ("cordless drill", "power drill", "drill/driver", "hand drill", "drill"),
    "impact_driver": ("impact driver",),
    "hand_saw": ("hand saw", "handsaw", "japanese pull saw", "pull saw", "panel saw"),
    "circular_saw": ("circular saw", "circ saw", "skilsaw", "track saw"),
    "miter_saw": ("miter saw", "mitre saw", "chop saw"),
    "table_saw": ("table saw", "tablesaw", "cabinet saw", "jobsite saw"),
    "jigsaw": ("jigsaw", "jig saw"),
    "router": ("router", "trim router", "plunge router"),
    "orbital_sander": ("orbital sander", "random orbit sander", "palm sander"),
    "pocket_hole_jig": ("pocket hole jig", "kreg jig", "pocket-hole jig"),
    "clamps": ("clamps", "bar clamps", "pipe clamps", "f-clamps"),
    "stud_finder": ("stud finder",),
    "level": ("spirit level", "torpedo level", "laser level", "4-foot level"),
}

_NEGATION_PREFIXES = (
    "no ",
    "don't own a ",
    "dont own a ",
    "do not own a ",
    "don't have a ",
    "dont have a ",
    "do not have a ",
    "without a ",
    "without ",
    "lack a ",
    "missing a ",
)


def extract_maker_preferences_from_text(text: str) -> dict[str, Any]:
    """Deterministically extract maker tools, skill level, workspace, units, and safety notes.

    Scrubs PII first (Boundary 3) so personal identifiers are never extracted into memory.
    Distinguishes owned tools ("I only own a cordless drill and hand saw") from negated tools
    ("I don't have a table saw").
    """
    clean_text = redact_pii_in_text(text)
    lowered = clean_text.lower()

    owned_tools: list[str] = []
    clauses = re.split(r"[.;!?\n]|\bbut\b|\bhowever\b", lowered)
    for clause in clauses:
        for canonical_tool, aliases in KNOWN_TOOL_ALIASES.items():
            for alias in aliases:
                pattern = re.compile(rf"\b{re.escape(alias)}\b")
                for match in pattern.finditer(clause):
                    local_prefix = clause[: match.start()]
                    if any(neg in local_prefix for neg in _NEGATION_PREFIXES):
                        continue
                    if canonical_tool not in owned_tools:
                        owned_tools.append(canonical_tool)
                    break

    skill_level: str | None = None
    if any(k in lowered for k in ("first time", "beginner", "newbie", "novice", "never built")):
        skill_level = "beginner"
    elif any(k in lowered for k in ("intermediate", "some experience", "weekend warrior")):
        skill_level = "intermediate"
    elif any(k in lowered for k in ("advanced", "experienced woodworker", "cabinetmaker")):
        skill_level = "advanced"

    workspace_type: str | None = None
    if any(k in lowered for k in ("apartment", "balcony", "small condo", "studio apartment")):
        workspace_type = "apartment_balcony"
    elif any(k in lowered for k in ("garage", "basement shop", "workshop")):
        workspace_type = "garage_shop"
    elif any(k in lowered for k in ("backyard", "driveway", "patio", "porch")):
        workspace_type = "outdoor_driveway_or_patio"

    preferred_units: str | None = None
    if any(k in lowered for k in ("prefer metric", "use millimeters", "in mm", "in cm", "metric units")):
        preferred_units = "metric"
    elif any(k in lowered for k in ("prefer imperial", "in inches", "imperial units")):
        preferred_units = "imperial"

    safety_notes: list[str] = []
    if any(k in lowered for k in ("herb", "vegetable", "edible", "food safe", "food-safe", "cutting board")):
        safety_notes.append("food_safe_finish_preferred")
    if any(k in lowered for k in ("toddler", "kids", "nursery", "baby", "child-safe")):
        safety_notes.append("child_safe_zero_voc")
    if any(k in lowered for k in ("dog", "cat", "pet-safe", "pets")):
        safety_notes.append("pet_safe_finish")

    extracted: dict[str, Any] = {}
    if owned_tools:
        extracted["owned_tools"] = owned_tools
    if skill_level:
        extracted["skill_level"] = skill_level
    if workspace_type:
        extracted["workspace_type"] = workspace_type
    if preferred_units:
        extracted["preferred_units"] = preferred_units
    if safety_notes:
        extracted["safety_notes"] = safety_notes
    return extracted


class MakerProfileStore:
    """Durable SQLite backing store for cross-session maker workshop profiles."""

    def __init__(self, db_path: str | Path | None = None) -> None:
        resolved = Path(db_path or get_settings().memory_db_path)
        resolved.parent.mkdir(parents=True, exist_ok=True)
        self.db_path = resolved
        self._init_schema_sync()

    def _init_schema_sync(self) -> None:
        with sqlite3.connect(self.db_path) as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS maker_profiles (
                    user_id TEXT PRIMARY KEY,
                    owned_tools_json TEXT NOT NULL DEFAULT '[]',
                    skill_level TEXT NOT NULL DEFAULT 'beginner',
                    workspace_type TEXT NOT NULL DEFAULT 'unspecified',
                    preferred_units TEXT NOT NULL DEFAULT 'imperial',
                    safety_notes_json TEXT NOT NULL DEFAULT '[]',
                    updated_at TEXT NOT NULL
                )
                """
            )
            conn.commit()

    def get_profile_sync(self, user_id: str) -> dict[str, Any]:
        """Synchronously read a maker's profile (used in fast tool/callback hydration)."""
        clean_uid = redact_pii_in_text(user_id or "default_maker")
        with sqlite3.connect(self.db_path) as conn:
            row = conn.execute(
                """
                SELECT owned_tools_json, skill_level, workspace_type, preferred_units,
                       safety_notes_json, updated_at
                FROM maker_profiles
                WHERE user_id = ?
                """,
                (clean_uid,),
            ).fetchone()
        if not row:
            return {
                "user_id": clean_uid,
                "owned_tools": [],
                "skill_level": "beginner",
                "workspace_type": "unspecified",
                "preferred_units": "imperial",
                "safety_notes": [],
                "found_existing_profile": False,
            }
        return {
            "user_id": clean_uid,
            "owned_tools": json.loads(row[0]),
            "skill_level": row[1],
            "workspace_type": row[2],
            "preferred_units": row[3],
            "safety_notes": json.loads(row[4]),
            "updated_at": row[5],
            "found_existing_profile": True,
        }

    async def upsert_preferences_async(
        self,
        user_id: str,
        updates: dict[str, Any],
    ) -> dict[str, Any]:
        """Asynchronously merge and persist PII-scrubbed maker preferences into SQLite."""
        clean_uid = redact_pii_in_text(user_id or "default_maker")
        sanitized_updates = redact_pii_in_value(updates)
        if not isinstance(sanitized_updates, dict):
            sanitized_updates = {}

        async with aiosqlite.connect(self.db_path) as db:
            cursor = await db.execute(
                """
                SELECT owned_tools_json, skill_level, workspace_type, preferred_units, safety_notes_json
                FROM maker_profiles WHERE user_id = ?
                """,
                (clean_uid,),
            )
            existing = await cursor.fetchone()

            if existing:
                merged_tools = list(json.loads(existing[0]))
                skill_level = existing[1]
                workspace_type = existing[2]
                preferred_units = existing[3]
                merged_notes = list(json.loads(existing[4]))
            else:
                merged_tools = []
                skill_level = "beginner"
                workspace_type = "unspecified"
                preferred_units = "imperial"
                merged_notes = []

            for tool in sanitized_updates.get("owned_tools", []):
                clean_tool = redact_pii_in_text(str(tool)).strip().lower()
                if clean_tool and clean_tool not in merged_tools:
                    merged_tools.append(clean_tool)

            if sanitized_updates.get("skill_level") in {"beginner", "intermediate", "advanced"}:
                skill_level = str(sanitized_updates["skill_level"])

            if sanitized_updates.get("workspace_type"):
                workspace_type = redact_pii_in_text(str(sanitized_updates["workspace_type"]))

            if sanitized_updates.get("preferred_units") in {"imperial", "metric"}:
                preferred_units = str(sanitized_updates["preferred_units"])

            for note in sanitized_updates.get("safety_notes", []):
                clean_note = redact_pii_in_text(str(note)).strip()
                if clean_note and clean_note not in merged_notes:
                    merged_notes.append(clean_note)

            now_iso = datetime.now(UTC).isoformat()
            await db.execute(
                """
                INSERT INTO maker_profiles (
                    user_id, owned_tools_json, skill_level, workspace_type,
                    preferred_units, safety_notes_json, updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(user_id) DO UPDATE SET
                    owned_tools_json = excluded.owned_tools_json,
                    skill_level = excluded.skill_level,
                    workspace_type = excluded.workspace_type,
                    preferred_units = excluded.preferred_units,
                    safety_notes_json = excluded.safety_notes_json,
                    updated_at = excluded.updated_at
                """,
                (
                    clean_uid,
                    json.dumps(merged_tools),
                    skill_level,
                    workspace_type,
                    preferred_units,
                    json.dumps(merged_notes),
                    now_iso,
                ),
            )
            await db.commit()

        return {
            "user_id": clean_uid,
            "owned_tools": merged_tools,
            "skill_level": skill_level,
            "workspace_type": workspace_type,
            "preferred_units": preferred_units,
            "safety_notes": merged_notes,
            "updated_at": now_iso,
        }

    async def replace_profile_async(
        self,
        *,
        user_id: str,
        owned_tools: list[str],
        skill_level: str = "beginner",
        workspace_type: str = "unspecified",
        preferred_units: str = "imperial",
        safety_notes: list[str] | None = None,
    ) -> dict[str, Any]:
        """Non-blocking async SQLite replacement for explicit UI profile updates."""
        clean_uid = redact_pii_in_text(user_id or "default_maker")
        clean_tools: list[str] = []
        for raw_tool in owned_tools:
            scrubbed = redact_pii_in_text(str(raw_tool)).strip().lower()
            if scrubbed and scrubbed not in clean_tools:
                clean_tools.append(scrubbed)

        valid_skill = (
            skill_level if skill_level in {"beginner", "intermediate", "advanced"} else "beginner"
        )
        clean_ws = redact_pii_in_text(workspace_type or "unspecified")
        valid_units = preferred_units if preferred_units in {"imperial", "metric"} else "imperial"
        clean_notes = [
            redact_pii_in_text(str(n)).strip() for n in (safety_notes or []) if str(n).strip()
        ]
        now_iso = datetime.now(UTC).isoformat()

        async with aiosqlite.connect(self.db_path) as db:
            await db.execute(
                """
                INSERT INTO maker_profiles (
                    user_id, owned_tools_json, skill_level, workspace_type,
                    preferred_units, safety_notes_json, updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(user_id) DO UPDATE SET
                    owned_tools_json = excluded.owned_tools_json,
                    skill_level = excluded.skill_level,
                    workspace_type = excluded.workspace_type,
                    preferred_units = excluded.preferred_units,
                    safety_notes_json = excluded.safety_notes_json,
                    updated_at = excluded.updated_at
                """,
                (
                    clean_uid,
                    json.dumps(clean_tools),
                    valid_skill,
                    clean_ws,
                    valid_units,
                    json.dumps(clean_notes),
                    now_iso,
                ),
            )
            await db.commit()

        return {
            "user_id": clean_uid,
            "owned_tools": clean_tools,
            "skill_level": valid_skill,
            "workspace_type": clean_ws,
            "preferred_units": valid_units,
            "safety_notes": clean_notes,
            "updated_at": now_iso,
            "found_existing_profile": True,
        }


def get_maker_profile_store(db_path: str | Path | None = None) -> MakerProfileStore:
    """Return a `MakerProfileStore` pointed at the configured SQLite memory DB."""
    return MakerProfileStore(db_path=db_path)


def _extract_user_id_from_context(callback_context: CallbackContext) -> str:
    """Safely inspect ADK `CallbackContext` for the active `user_id`."""
    inv = getattr(callback_context, "_invocation_context", None)
    session = getattr(inv, "session", None)
    user_id = getattr(callback_context, "user_id", None) or getattr(session, "user_id", None)
    return str(user_id or "default_maker")


def _extract_latest_user_utterances(callback_context: CallbackContext) -> str:
    """Gather recent user text events from the session for preference extraction."""
    chunks: list[str] = []
    user_content = getattr(callback_context, "user_content", None)
    if user_content and getattr(user_content, "parts", None):
        for part in user_content.parts:
            text_val = getattr(part, "text", None)
            if text_val:
                chunks.append(text_val)

    inv = getattr(callback_context, "_invocation_context", None)
    session = getattr(inv, "session", None)
    events = getattr(session, "events", None) or []
    for ev in events[-6:]:
        if getattr(ev, "author", None) == "user":
            content = getattr(ev, "content", None)
            for part in getattr(content, "parts", None) or []:
                text_val = getattr(part, "text", None)
                if text_val:
                    chunks.append(text_val)
    return "\n".join(chunks)


async def initialize_session_state_callback(
    callback_context: CallbackContext,
) -> genai_types.Content | None:
    """Ensure required session state keys exist and hydrate from persistent maker memory."""
    state = callback_context.state
    user_id = _extract_user_id_from_context(callback_context)
    saved_profile = get_maker_profile_store().get_profile_sync(user_id)

    for key, default_val in DEFAULT_SESSION_STATE.items():
        if key not in state:
            if key == "user:owned_tools" and saved_profile["owned_tools"]:
                state[key] = list(saved_profile["owned_tools"])
            elif key == "user:skill_level" and saved_profile["found_existing_profile"]:
                state[key] = saved_profile["skill_level"]
            elif key == "user:workspace_type" and saved_profile["found_existing_profile"]:
                state[key] = saved_profile["workspace_type"]
            elif key == "user:preferred_units" and saved_profile["found_existing_profile"]:
                state[key] = saved_profile["preferred_units"]
            elif key == "user:safety_notes" and saved_profile["safety_notes"]:
                state[key] = list(saved_profile["safety_notes"])
            else:
                state[key] = (
                    list(default_val)
                    if isinstance(default_val, list)
                    else dict(default_val)
                    if isinstance(default_val, dict)
                    else default_val
                )
    return None


async def _consolidate_maker_memory_background(
    *,
    user_id: str,
    session_id: str | None,
    invocation_id: str | None,
    raw_user_text: str,
    state_snapshot: dict[str, Any],
    db_path: str | None = None,
) -> None:
    """Background coroutine that extracts maker preferences and persists them to SQLite."""
    started = time.perf_counter()
    try:
        with traced_span(
            "shopbench.async_memory.consolidate",
            {
                "shopbench.user_id": user_id,
                "shopbench.session_id": session_id or "unknown",
            },
        ):
            extracted = extract_maker_preferences_from_text(raw_user_text)
            # Merge any tools/settings explicitly updated in `user:*` session state during the turn
            state_tools = state_snapshot.get("user:owned_tools") or []
            if state_tools:
                merged = list(extracted.get("owned_tools", []))
                for item in state_tools:
                    if item not in merged:
                        merged.append(item)
                extracted["owned_tools"] = merged

            if state_snapshot.get("user:skill_level") in {"beginner", "intermediate", "advanced"}:
                extracted.setdefault("skill_level", state_snapshot["user:skill_level"])
            if (
                state_snapshot.get("user:workspace_type")
                and state_snapshot.get("user:workspace_type") != "unspecified"
            ):
                extracted.setdefault("workspace_type", state_snapshot["user:workspace_type"])
            if state_snapshot.get("user:preferred_units") in {"imperial", "metric"}:
                extracted.setdefault("preferred_units", state_snapshot["user:preferred_units"])

            if not extracted:
                return

            store = get_maker_profile_store(db_path=db_path)
            updated_profile = await store.upsert_preferences_async(user_id, extracted)
            elapsed_ms = (time.perf_counter() - started) * 1000.0
            log_structured_event(
                logger,
                "async_memory_consolidated",
                session_id=session_id,
                invocation_id=invocation_id,
                agent_name="shopbench_foreman",
                latency_ms=elapsed_ms,
                payload={
                    "user_id": user_id,
                    "extracted_keys": sorted(extracted.keys()),
                    "owned_tools_count": len(updated_profile.get("owned_tools", [])),
                    "workspace_type": updated_profile.get("workspace_type"),
                },
            )
    except Exception as exc:
        elapsed_ms = (time.perf_counter() - started) * 1000.0
        log_structured_event(
            logger,
            "async_memory_error",
            severity="ERROR",
            message=f"Background memory consolidation failed: {exc}",
            session_id=session_id,
            invocation_id=invocation_id,
            agent_name="shopbench_foreman",
            latency_ms=elapsed_ms,
            payload={"error_type": type(exc).__name__},
        )


async def schedule_async_memory_consolidation(
    callback_context: CallbackContext,
) -> genai_types.Content | None:
    """Non-blocking `after_agent_callback` spawning background maker profile consolidation.

    Updates in-session `user:*` state keys immediately (scrubbed of PII) and fires
    `asyncio.create_task` for SQLite persistence + optional ADK memory service sync
    so zero I/O latency is added to the user-facing response.
    """
    user_id = _extract_user_id_from_context(callback_context)
    inv = getattr(callback_context, "_invocation_context", None)
    session = getattr(inv, "session", None)
    session_id = getattr(session, "id", None)
    invocation_id = getattr(callback_context, "invocation_id", None)
    raw_user_text = _extract_latest_user_utterances(callback_context)

    # Synchronize newly detected preferences into `user:*` session state (Boundary 3 scrubbed)
    quick_extracted = extract_maker_preferences_from_text(raw_user_text)
    if quick_extracted.get("owned_tools"):
        existing_tools = list(callback_context.state.get("user:owned_tools") or [])
        for tool_name in quick_extracted["owned_tools"]:
            if tool_name not in existing_tools:
                existing_tools.append(tool_name)
        callback_context.state["user:owned_tools"] = existing_tools
    if quick_extracted.get("skill_level"):
        callback_context.state["user:skill_level"] = quick_extracted["skill_level"]
    if quick_extracted.get("workspace_type"):
        callback_context.state["user:workspace_type"] = quick_extracted["workspace_type"]
    if quick_extracted.get("preferred_units"):
        callback_context.state["user:preferred_units"] = quick_extracted["preferred_units"]
    if quick_extracted.get("safety_notes"):
        existing_notes = list(callback_context.state.get("user:safety_notes") or [])
        for note in quick_extracted["safety_notes"]:
            if note not in existing_notes:
                existing_notes.append(note)
        callback_context.state["user:safety_notes"] = existing_notes

    state_snapshot = {
        "user:owned_tools": list(callback_context.state.get("user:owned_tools") or []),
        "user:skill_level": callback_context.state.get("user:skill_level"),
        "user:workspace_type": callback_context.state.get("user:workspace_type"),
        "user:preferred_units": callback_context.state.get("user:preferred_units"),
    }

    task = asyncio.create_task(
        _consolidate_maker_memory_background(
            user_id=user_id,
            session_id=session_id,
            invocation_id=invocation_id,
            raw_user_text=raw_user_text,
            state_snapshot=state_snapshot,
        ),
        name=f"shopbench-memory-{session_id or 'local'}",
    )
    _PENDING_MEMORY_TASKS.add(task)
    task.add_done_callback(_PENDING_MEMORY_TASKS.discard)
    return None


async def await_pending_memory_tasks(timeout_seconds: float = 5.0) -> int:
    """Await any in-flight background memory consolidation tasks (used in CLI exit & tests)."""
    if not _PENDING_MEMORY_TASKS:
        return 0
    tasks = list(_PENDING_MEMORY_TASKS)
    await asyncio.wait(tasks, timeout=timeout_seconds)
    return len(tasks)
