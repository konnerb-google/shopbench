"""Pipeline Stage #3: Tool-free ShopBench Build Sheet presenter (`output_schema=ShopBenchBlueprint`)."""

from __future__ import annotations

from google.adk.agents import LlmAgent

from shopbench.config.settings import get_settings
from shopbench.prompts import BLUEPRINT_PRESENTER_INSTRUCTION
from shopbench.schemas import ShopBenchBlueprint


def create_blueprint_presenter_agent() -> LlmAgent:
    """Create tool-free `blueprint_presenter_agent` on the fast Flash tier with `ShopBenchBlueprint`."""
    settings = get_settings()
    return LlmAgent(
        name="blueprint_presenter_agent",
        model=settings.fast_model,
        description=(
            "Formats the approved engineering blueprint into a polished ShopBenchBlueprint "
            "complete with BOM, nominal-vs-actual cut schedule, PPE checklist, and pickup offer."
        ),
        instruction=BLUEPRINT_PRESENTER_INSTRUCTION,
        tools=[],
        output_schema=ShopBenchBlueprint,
        output_key="temp:final_blueprint",
        disallow_transfer_to_parent=True,
        disallow_transfer_to_peers=True,
    )
