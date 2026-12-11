"""Tests for DatabaseSessionService persistence, async memory, ADK architecture, and eval schemas."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from unittest.mock import patch

import pytest
from google.adk.agents import LlmAgent, LoopAgent, ParallelAgent, SequentialAgent
from google.adk.evaluation.eval_config import EvalConfig
from google.adk.evaluation.eval_set import EvalSet
from google.genai import types as genai_types

from shopbench.agent import create_shopbench_app
from shopbench.config.settings import PROJECT_ROOT, ShopBenchSettings, reset_settings_cache
from shopbench.memory.async_memory import (
    MakerProfileStore,
    await_pending_memory_tasks,
    extract_maker_preferences_from_text,
    schedule_async_memory_consolidation,
)
from shopbench.runner import ShopBenchPersistentRunner


@dataclass
class _FakeSession:
    id: str = "sess_mem_01"
    user_id: str = "maker_persist_01"
    events: list[Any] = field(default_factory=list)


@dataclass
class _FakeInvContext:
    session: _FakeSession = field(default_factory=_FakeSession)


@dataclass
class _FakeCallbackContext:
    user_id: str = "maker_persist_01"
    invocation_id: str = "inv_mem_01"
    state: dict[str, Any] = field(default_factory=dict)
    user_content: genai_types.Content | None = None
    _invocation_context: _FakeInvContext = field(default_factory=_FakeInvContext)


def test_extract_maker_preferences_distinguishes_owned_vs_negated_tools() -> None:
    text = (
        "I'm a beginner working on my apartment balcony. I only own a cordless drill and a hand saw; "
        "I don't own a table saw or a miter saw. Building an herb planter!"
    )
    extracted = extract_maker_preferences_from_text(text)
    assert "cordless_drill" in extracted["owned_tools"]
    assert "hand_saw" in extracted["owned_tools"]
    assert "table_saw" not in extracted["owned_tools"]
    assert "miter_saw" not in extracted["owned_tools"]
    assert extracted["skill_level"] == "beginner"
    assert extracted["workspace_type"] == "apartment_balcony"
    assert "food_safe_finish_preferred" in extracted["safety_notes"]


@pytest.mark.asyncio
async def test_async_memory_callback_persists_in_background_without_blocking(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    mem_db = tmp_path / "async_maker_mem.db"
    monkeypatch.setenv("MEMORY_DB_PATH", str(mem_db))
    reset_settings_cache()
    try:
        cb_ctx = _FakeCallbackContext(
            user_content=genai_types.Content(
                role="user",
                parts=[
                    genai_types.Part.from_text(
                        text="I live in a small apartment and own a cordless drill, clamps, and a hand saw."
                    )
                ],
            )
        )
        result = await schedule_async_memory_consolidation(cb_ctx)  # type: ignore[arg-type]
        assert result is None
        await await_pending_memory_tasks(timeout_seconds=5.0)

        profile = MakerProfileStore(db_path=mem_db).get_profile_sync("maker_persist_01")
        assert profile["found_existing_profile"] is True
        assert "cordless_drill" in profile["owned_tools"]
        assert "hand_saw" in profile["owned_tools"]
        assert "clamps" in profile["owned_tools"]
        assert profile["workspace_type"] == "apartment_balcony"
    finally:
        reset_settings_cache()


@pytest.mark.asyncio
async def test_database_session_service_runner_persists_across_restarts(tmp_path: Path) -> None:
    sqlite_file = tmp_path / "sessions_test.db"
    db_url = f"sqlite+aiosqlite:///{sqlite_file}"

    # Instance 1 creates session with maker state
    runner_1 = ShopBenchPersistentRunner(db_url=db_url, use_mcp=False)
    try:
        created = await runner_1.get_or_create_session(
            user_id="maker_restart",
            session_id="weekend_session_42",
            initial_state={
                "user:owned_tools": ["cordless_drill", "hand_saw"],
                "user:workspace_type": "garage_shop",
            },
        )
        assert created.id == "weekend_session_42"
    finally:
        await runner_1.close()

    # Instance 2 (simulating full process restart) reloads exact state from SQLite
    runner_2 = ShopBenchPersistentRunner(db_url=db_url, use_mcp=False)
    try:
        reloaded = await runner_2.get_or_create_session(
            user_id="maker_restart",
            session_id="weekend_session_42",
        )
        assert reloaded.state["user:owned_tools"] == ["cordless_drill", "hand_saw"]
        assert reloaded.state["user:workspace_type"] == "garage_shop"
    finally:
        await runner_2.close()


def test_adk_multi_agent_architecture_model_routing_and_output_schema_safety() -> None:
    app_instance = create_shopbench_app(use_mcp=False)
    assert app_instance.name == "shopbench"
    assert app_instance.events_compaction_config is not None
    assert app_instance.events_compaction_config.compaction_interval == 4
    assert app_instance.events_compaction_config.overlap_size == 1
    assert app_instance.resumability_config is not None
    assert app_instance.resumability_config.is_resumable is True
    assert len(app_instance.plugins) == 2

    foreman = app_instance.root_agent
    assert isinstance(foreman, LlmAgent)
    assert foreman.name == "shopbench_foreman"
    assert foreman.model == "gemini-2.5-flash"

    pipeline = foreman.sub_agents[0]
    assert isinstance(pipeline, SequentialAgent)
    scouts, loop_stage, presenter = pipeline.sub_agents
    assert isinstance(scouts, ParallelAgent)
    assert isinstance(loop_stage, LoopAgent)
    assert loop_stage.max_iterations == 3
    assert isinstance(presenter, LlmAgent)

    designer, critic = loop_stage.sub_agents
    assert isinstance(designer, LlmAgent)
    assert isinstance(critic, LlmAgent)
    # Strategic Pro-tier routing for synthesis & critique
    assert designer.model == "gemini-2.5-pro"
    assert critic.model == "gemini-2.5-pro"
    assert presenter.model == "gemini-2.5-flash"

    # ADK Compatibility Rule: output_schema ONLY on tool-free LlmAgents!
    def _walk_agents(node: Any) -> list[LlmAgent]:
        found: list[LlmAgent] = []
        if isinstance(node, LlmAgent):
            found.append(node)
        for child in getattr(node, "sub_agents", []) or []:
            found.extend(_walk_agents(child))
        return found

    all_llm_agents = _walk_agents(foreman)
    assert len(all_llm_agents) == 6
    for llm_agent in all_llm_agents:
        if llm_agent.output_schema is not None:
            assert len(llm_agent.tools) == 0, (
                f"{llm_agent.name} has both output_schema and tools, violating ADK version safety!"
            )


def test_secret_manager_resolution_in_settings() -> None:
    settings = ShopBenchSettings(
        GEMINI_API_KEY=None,
        GOOGLE_GENAI_USE_VERTEXAI=False,
        USE_SECRET_MANAGER=True,
        GCP_PROJECT_ID="demo-gcp-project",
        GEMINI_API_KEY_SECRET_ID="shopbench-gemini-api-key",
    )
    with patch(
        "shopbench.config.settings.fetch_secret_from_gcp",
        return_value="fetched-test-secret-value",
    ) as mock_fetch:
        resolved = settings.resolve_runtime_secrets()
        assert resolved == "fetched-test-secret-value"
        mock_fetch.assert_called_once_with(
            project_id="demo-gcp-project",
            secret_id="shopbench-gemini-api-key",
            version_id="latest",
        )


def test_catalog_and_adk_eval_json_datasets_validate_cleanly() -> None:
    catalog_path = PROJECT_ROOT / "shopbench" / "data" / "hardware_catalog.json"
    catalog = json.loads(catalog_path.read_text(encoding="utf-8"))
    assert len(catalog["items"]) >= 30

    config = EvalConfig.model_validate_json(
        (PROJECT_ROOT / "eval" / "test_config.json").read_text(encoding="utf-8")
    )
    assert "tool_trajectory_avg_score" in config.criteria

    golden = EvalSet.model_validate_json(
        (PROJECT_ROOT / "eval" / "shopbench_golden.evalset.json").read_text(encoding="utf-8")
    )
    assert len(golden.eval_cases) == 4

    smoke = EvalSet.model_validate_json(
        (PROJECT_ROOT / "eval" / "shopbench_smoke.test.json").read_text(encoding="utf-8")
    )
    assert len(smoke.eval_cases) == 1
