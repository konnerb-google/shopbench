"""Standalone runnable ADK Runner wired with persistent DatabaseSessionService (Pillar 2, Criterion 7).

Usage:
    # Interactive multi-turn CLI (persists sessions to ./data/shopbench_sessions.db):
    python -m shopbench.runner --user-id maker_alex --session-id weekend_shelves

    # Single-turn non-interactive invocation:
    python -m shopbench.runner --prompt "What is the actual size of a 2x4?" --session-id demo1
"""

from __future__ import annotations

import argparse
import asyncio
import sys
from typing import Any

from google.adk.apps import App
from google.adk.runners import Runner
from google.adk.sessions import Session
from google.genai import types as genai_types

from shopbench.agent import create_shopbench_app
from shopbench.config.settings import get_settings
from shopbench.memory.async_memory import await_pending_memory_tasks
from shopbench.memory.session_store import (
    build_session_state_defaults,
    create_database_session_service,
)
from shopbench.observability.logging import get_logger, log_structured_event
from shopbench.observability.tracing import configure_tracing

logger = get_logger("shopbench.runner")


class ShopBenchPersistentRunner:
    """Production ADK Runner actively backed by `DatabaseSessionService`."""

    def __init__(
        self,
        *,
        db_url: str | None = None,
        use_mcp: bool | None = None,
        custom_app: App | None = None,
    ) -> None:
        configure_tracing()
        self.settings = get_settings()
        self.app = custom_app or create_shopbench_app(use_mcp=use_mcp)
        self.session_service = create_database_session_service(db_url=db_url)
        self.runner = Runner(
            app=self.app,
            session_service=self.session_service,
        )

    async def get_or_create_session(
        self,
        *,
        user_id: str,
        session_id: str,
        initial_state: dict[str, Any] | None = None,
    ) -> Session:
        """Load an existing session from SQLite/Postgres or create a fresh one with defaults."""
        existing = await self.session_service.get_session(
            app_name=self.app.name,
            user_id=user_id,
            session_id=session_id,
        )
        if existing is not None:
            return existing
        return await self.session_service.create_session(
            app_name=self.app.name,
            user_id=user_id,
            session_id=session_id,
            state=build_session_state_defaults(initial_state),
        )

    async def send_user_message(
        self,
        *,
        user_id: str,
        session_id: str,
        message_text: str,
        auto_approve_hitl: bool | None = None,
    ) -> dict[str, Any]:
        """Run one user turn against the persistent session and handle optional HITL confirmation.

        Args:
            user_id: Persistent maker identifier.
            session_id: Conversation session identifier.
            message_text: Raw user prompt text.
            auto_approve_hitl: When `True` or `False`, automatically responds to any
                `adk_request_confirmation` pause. When `None`, returns the pending confirmation
                call metadata so the caller/CLI can prompt the human interactively.

        Returns:
            Dict with `responses` (list[str]), `confirmation_requests` (list[dict]),
            and `session_id`.
        """
        await self.get_or_create_session(user_id=user_id, session_id=session_id)
        content = genai_types.Content(
            role="user",
            parts=[genai_types.Part.from_text(text=message_text)],
        )

        texts: list[str] = []
        confirmations: list[dict[str, Any]] = []

        async for event in self.runner.run_async(
            user_id=user_id,
            session_id=session_id,
            new_message=content,
        ):
            ev_content = getattr(event, "content", None)
            for part in getattr(ev_content, "parts", None) or []:
                if getattr(part, "text", None):
                    texts.append(part.text)
                fn_call = getattr(part, "function_call", None)
                if fn_call and getattr(fn_call, "name", "") == "adk_request_confirmation":
                    confirmations.append(
                        {
                            "id": fn_call.id,
                            "name": fn_call.name,
                            "args": dict(fn_call.args or {}),
                        }
                    )

        if confirmations and auto_approve_hitl is not None:
            for conf in confirmations:
                resume_text = await self.respond_to_confirmation(
                    user_id=user_id,
                    session_id=session_id,
                    confirmation_call_id=conf["id"],
                    confirmed=auto_approve_hitl,
                )
                texts.extend(resume_text)
            confirmations = []

        await await_pending_memory_tasks(timeout_seconds=3.0)
        return {
            "session_id": session_id,
            "responses": texts,
            "confirmation_requests": confirmations,
        }

    async def respond_to_confirmation(
        self,
        *,
        user_id: str,
        session_id: str,
        confirmation_call_id: str,
        confirmed: bool,
    ) -> list[str]:
        """Resume a paused HITL `adk_request_confirmation` invocation."""
        confirmation_part = genai_types.Part(
            function_response=genai_types.FunctionResponse(
                id=confirmation_call_id,
                name="adk_request_confirmation",
                response={"confirmed": confirmed},
            )
        )
        resume_msg = genai_types.Content(role="user", parts=[confirmation_part])
        texts: list[str] = []
        async for event in self.runner.run_async(
            user_id=user_id,
            session_id=session_id,
            new_message=resume_msg,
        ):
            ev_content = getattr(event, "content", None)
            for part in getattr(ev_content, "parts", None) or []:
                if getattr(part, "text", None):
                    texts.append(part.text)
        await await_pending_memory_tasks(timeout_seconds=3.0)
        return texts

    async def close(self) -> None:
        """Cleanly close runner resources and flush pending memory tasks."""
        await await_pending_memory_tasks(timeout_seconds=5.0)
        await self.runner.close()


def _write_cli(line: str = "") -> None:
    """Write directly to stdout without using bare `print()`."""
    sys.stdout.write(f"{line}\n")
    sys.stdout.flush()


async def _run_cli_async(args: argparse.Namespace) -> int:
    persistent_runner = ShopBenchPersistentRunner(db_url=args.session_db_url)
    log_structured_event(
        logger,
        "cli_runner_started",
        session_id=args.session_id,
        payload={"user_id": args.user_id},
    )
    try:
        if args.prompt:
            result = await persistent_runner.send_user_message(
                user_id=args.user_id,
                session_id=args.session_id,
                message_text=args.prompt,
                auto_approve_hitl=True if args.yes else None,
            )
            for chunk in result["responses"]:
                _write_cli(chunk)
            for conf in result["confirmation_requests"]:
                _write_cli(f"\n[HITL Confirmation Paused] {conf['args']}")
            return 0

        _write_cli("================================================================")
        _write_cli(" ShopBench — Weekend DIY & Woodworking Project Engineer (CLI)")
        _write_cli(f" Persistent Session: {args.session_id} | Maker ID: {args.user_id}")
        _write_cli(" Type 'exit' or 'quit' to close the workbench.")
        _write_cli("================================================================")

        while True:
            sys.stdout.write("\nMaker > ")
            sys.stdout.flush()
            raw_line = sys.stdin.readline()
            if not raw_line:
                break
            user_input = raw_line.strip()
            if not user_input:
                continue
            if user_input.lower() in {"exit", "quit"}:
                break

            turn = await persistent_runner.send_user_message(
                user_id=args.user_id,
                session_id=args.session_id,
                message_text=user_input,
            )
            for chunk in turn["responses"]:
                _write_cli(f"\nShopBench > {chunk}")

            for conf in turn["confirmation_requests"]:
                _write_cli("\n[HITL APPROVAL REQUIRED — Hardware Pickup Cart]")
                _write_cli(str(conf["args"]))
                sys.stdout.write("Approve this pickup reservation? [y/N]: ")
                sys.stdout.flush()
                decision = sys.stdin.readline().strip().lower() in {"y", "yes"}
                resumed = await persistent_runner.respond_to_confirmation(
                    user_id=args.user_id,
                    session_id=args.session_id,
                    confirmation_call_id=conf["id"],
                    confirmed=decision,
                )
                for chunk in resumed:
                    _write_cli(f"\nShopBench > {chunk}")
        return 0
    finally:
        await persistent_runner.close()


def main(argv: list[str] | None = None) -> int:
    """CLI entrypoint for `python -m shopbench.runner` and `shopbench-cli`."""
    parser = argparse.ArgumentParser(
        description="Run ShopBench with persistent SQLite/Postgres DatabaseSessionService."
    )
    parser.add_argument("--user-id", default="default_maker", help="Persistent maker user ID.")
    parser.add_argument("--session-id", default="shopbench_local_session", help="Session ID.")
    parser.add_argument(
        "--session-db-url",
        default=None,
        help="Optional override for SESSION_DB_URL (defaults to sqlite+aiosqlite:///./data/shopbench_sessions.db).",
    )
    parser.add_argument("--prompt", default=None, help="Run a single prompt and exit.")
    parser.add_argument(
        "--yes",
        action="store_true",
        help="Automatically approve HITL confirmation in single-prompt mode.",
    )
    parsed = parser.parse_args(argv)
    return asyncio.run(_run_cli_async(parsed))


if __name__ == "__main__":
    raise SystemExit(main())
