"""Root multi-agent orchestration and ADK App definition for ShopBench.

Architecture:
- `shopbench_foreman` (`root_agent`, `LlmAgent` on `gemini-2.5-flash`)
  ├── Quick catalog/profile tools + HITL `reserve_hardware_pickup_cart` (`require_confirmation=True`)
  └── `diy_build_pipeline` (`SequentialAgent`)
        ├── Stage 1: `project_engineering_scouts` (`ParallelAgent`)
        │     ├── `lumber_and_catalog_scout_agent` (Cut-list FFD math + Local stdio MCP Catalog)
        │     └── `load_and_tool_auditor_agent` (Beam sag/anchor physics + Owned-tool compatibility)
        ├── Stage 2: `build_refinement_loop` (`LoopAgent`, `max_iterations=3`)
        │     ├── `shop_designer_agent` (`gemini-2.5-pro`, tool-free, `output_schema=ShopBenchDraftBlueprint`)
        │     └── `build_safety_critic_agent` (`gemini-2.5-pro`, `approve_build_blueprint` exit tool)
        └── Stage 3: `blueprint_presenter_agent` (`gemini-2.5-flash`, tool-free, `output_schema=ShopBenchBlueprint`)

Wrapped in an ADK `App`:
- `EventsCompactionConfig(compaction_interval=..., overlap_size=...)`
- `ResumabilityConfig(is_resumable=True)` for HITL pickup cart confirmation pauses
- `plugins=[SafetyGuardrailsPlugin(), ObservabilityPlugin()]`
"""

from __future__ import annotations

from google.adk.agents import LlmAgent, LoopAgent, ParallelAgent, SequentialAgent
from google.adk.agents.context_cache_config import ContextCacheConfig
from google.adk.apps import App, ResumabilityConfig
from google.adk.apps.app import EventsCompactionConfig
from google.adk.tools import FunctionTool

from shopbench.config.settings import get_settings
from shopbench.mcp_server.hardware_catalog_mcp import (
    get_hardware_sku_details,
    search_hardware_and_lumber_catalog,
)
from shopbench.memory.async_memory import (
    initialize_session_state_callback,
    schedule_async_memory_consolidation,
)
from shopbench.observability.tracing import configure_tracing
from shopbench.plugins.observability_plugin import ObservabilityPlugin
from shopbench.plugins.safety_guardrails_plugin import SafetyGuardrailsPlugin
from shopbench.prompts import FOREMAN_INSTRUCTION
from shopbench.sub_agents import (
    create_blueprint_presenter_agent,
    create_build_safety_critic_agent,
    create_load_and_tool_auditor_agent,
    create_lumber_and_catalog_scout_agent,
    create_shop_designer_agent,
)
from shopbench.tools.pickup_cart_tools import reserve_hardware_pickup_cart_tool
from shopbench.tools.workshop_memory_tools import recall_maker_workshop_profile

configure_tracing()


def create_diy_build_pipeline(*, use_mcp: bool | None = None) -> SequentialAgent:
    """Construct the 3-stage `SequentialAgent` (`ParallelAgent` -> `LoopAgent` -> Presenter)."""
    project_engineering_scouts = ParallelAgent(
        name="project_engineering_scouts",
        description=(
            "Concurrently computes waste-minimized nominal-vs-actual cut lists, queries the "
            "hardware catalog via MCP, audits structural sag/anchors, and checks tool fit."
        ),
        sub_agents=[
            create_lumber_and_catalog_scout_agent(use_mcp=use_mcp),
            create_load_and_tool_auditor_agent(),
        ],
    )

    build_refinement_loop = LoopAgent(
        name="build_refinement_loop",
        description=(
            "Iteratively synthesizes and critiques the DIY build blueprint up to 3 passes until "
            "structural safety (>=2.0x), tool feasibility, finish suitability, budget, and PPE pass."
        ),
        max_iterations=3,
        sub_agents=[
            create_shop_designer_agent(),
            create_build_safety_critic_agent(),
        ],
    )

    blueprint_presenter = create_blueprint_presenter_agent()

    return SequentialAgent(
        name="diy_build_pipeline",
        description=(
            "Full end-to-end DIY woodworking project engineering pipeline: parallel lumber/load "
            "scouts, iterative Pro-tier safety & tool refinement loop, and final build sheet."
        ),
        sub_agents=[
            project_engineering_scouts,
            build_refinement_loop,
            blueprint_presenter,
        ],
    )


def create_shopbench_foreman(*, use_mcp: bool | None = None) -> LlmAgent:
    """Construct the root `shopbench_foreman` coordinator agent."""
    settings = get_settings()
    pipeline = create_diy_build_pipeline(use_mcp=use_mcp)
    return LlmAgent(
        name="shopbench_foreman",
        model=settings.fast_model,
        description=(
            "ShopBench veteran woodworker & weekend DIY project engineer coordinator. Answers "
            "quick lumber/finish/tool questions, delegates complete builds to diy_build_pipeline, "
            "and manages HITL-confirmed hardware pickup reservations."
        ),
        instruction=FOREMAN_INSTRUCTION,
        tools=[
            FunctionTool(recall_maker_workshop_profile),
            FunctionTool(search_hardware_and_lumber_catalog),
            FunctionTool(get_hardware_sku_details),
            reserve_hardware_pickup_cart_tool,
        ],
        sub_agents=[pipeline],
        before_agent_callback=initialize_session_state_callback,
        after_agent_callback=schedule_async_memory_consolidation,
    )


def create_shopbench_app(*, use_mcp: bool | None = None) -> App:
    """Create the configured ADK `App` with history compaction, context caching, HITL, and plugins."""
    settings = get_settings()
    foreman = create_shopbench_foreman(use_mcp=use_mcp)
    return App(
        name=settings.app_name,
        root_agent=foreman,
        events_compaction_config=EventsCompactionConfig(
            compaction_interval=settings.compaction_interval,
            overlap_size=settings.compaction_overlap_size,
        ),
        context_cache_config=ContextCacheConfig(
            cache_intervals=10,
            ttl_seconds=1800,
            min_tokens=2048,
        ),
        resumability_config=ResumabilityConfig(is_resumable=True),
        plugins=[
            SafetyGuardrailsPlugin(),
            ObservabilityPlugin(),
        ],
    )


# Module-level exports discovered automatically by `adk web`, `adk api_server`, and `adk eval`
app = create_shopbench_app()
root_agent = app.root_agent
shopbench_foreman = root_agent
