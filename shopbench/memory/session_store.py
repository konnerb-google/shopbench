"""ADK DatabaseSessionService factory and structured session state management (Pillar 2, Criterion 7).

Persists structured session state across turns and process restarts via SQLite
(`sqlite+aiosqlite:///./data/shopbench_sessions.db` by default) or Cloud SQL / PostgreSQL
when `SESSION_DB_URL` is overridden.

Structured Session State Keys:
- `user:owned_tools`: list[str] of normalized tools in the maker's shop
- `user:skill_level`: 'beginner' | 'intermediate' | 'advanced'
- `user:workspace_type`: e.g., 'apartment_balcony', 'garage_shop', 'backyard_patio'
- `user:preferred_units`: 'imperial' | 'metric'
- `user:safety_notes`: list[str] such as 'pet_safe_finish', 'child_safe_finish'
- `temp:active_blueprint`: latest synthesized draft/final blueprint dictionary
- `temp:pending_cart`: latest validated hardware pickup cart summary
"""

from __future__ import annotations

from collections.abc import Mapping
from copy import deepcopy
from pathlib import Path
from typing import Any

from google.adk.sessions import DatabaseSessionService

from shopbench.config.settings import get_settings
from shopbench.observability.logging import get_logger, log_structured_event
from shopbench.security.pii_redactor import redact_pii_in_mapping

logger = get_logger("shopbench.memory.session_store")

DEFAULT_SESSION_STATE: dict[str, Any] = {
    "user:owned_tools": [],
    "user:skill_level": "beginner",
    "user:workspace_type": "unspecified",
    "user:preferred_units": "imperial",
    "user:safety_notes": [],
    "temp:active_blueprint": {},
    "temp:pending_cart": {},
    "temp:engineering_scouts_summary": "",
    "temp:critic_feedback": "Initial pass — no prior critique.",
}


def build_session_state_defaults(overrides: Mapping[str, Any] | None = None) -> dict[str, Any]:
    """Return a fresh, PII-scrubbed initial session state dictionary."""
    base = deepcopy(DEFAULT_SESSION_STATE)
    if overrides:
        base.update(redact_pii_in_mapping(overrides))
    return sanitize_session_state(base)


def sanitize_session_state(state: Mapping[str, Any]) -> dict[str, Any]:
    """Enforce Boundary 3 PII scrubbing before state hits DatabaseSessionService."""
    return redact_pii_in_mapping(state)


def _ensure_sqlite_parent_dir(db_url: str) -> None:
    """Create parent directory when `db_url` points to a local file-backed SQLite DB."""
    if not db_url.startswith("sqlite"):
        return
    if ":memory:" in db_url:
        return
    prefix_split = db_url.split(":///", maxsplit=1)
    if len(prefix_split) == 2 and prefix_split[1]:
        db_file = Path(prefix_split[1])
        db_file.parent.mkdir(parents=True, exist_ok=True)


def create_database_session_service(db_url: str | None = None) -> DatabaseSessionService:
    """Instantiate ADK's `DatabaseSessionService` wired to `SESSION_DB_URL`.

    Args:
        db_url: Optional explicit SQLAlchemy async URL override. Defaults to
            `get_settings().session_db_url` (`sqlite+aiosqlite:///./data/shopbench_sessions.db`).

    Returns:
        Configured `DatabaseSessionService` ready for ADK `Runner`.
    """
    resolved_url = db_url or get_settings().session_db_url
    _ensure_sqlite_parent_dir(resolved_url)
    log_structured_event(
        logger,
        "database_session_service_initialized",
        payload={"db_scheme": resolved_url.split(":", maxsplit=1)[0]},
    )
    return DatabaseSessionService(db_url=resolved_url)
