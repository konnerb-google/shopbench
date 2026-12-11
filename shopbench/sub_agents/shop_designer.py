"""Loop Stage #1: Tool-free multi-constraint build designer (`output_schema=ShopBenchDraftBlueprint`)."""

from __future__ import annotations

from google.adk.agents import LlmAgent

from shopbench.config.settings import get_settings
from shopbench.prompts import SHOP_DESIGNER_INSTRUCTION
from shopbench.schemas import ShopBenchDraftBlueprint


def create_shop_designer_agent() -> LlmAgent:
    """Create tool-free `shop_designer_agent` on the Pro reasoning tier with strict `output_schema`.

    Sets `disallow_transfer_to_parent=True` and `disallow_transfer_to_peers=True` with `tools=[]`
    so `output_schema` works cleanly across all `google-adk` versions without tool conflicts.
    """
    settings = get_settings()
    return LlmAgent(
        name="shop_designer_agent",
        model=settings.reasoning_model,
        description=(
            "Synthesizes grounded cut lists, structural anchors, tool workarounds, finishes, "
            "PPE, and BOM pricing into a schema-validated ShopBenchDraftBlueprint."
        ),
        instruction=SHOP_DESIGNER_INSTRUCTION,
        tools=[],
        output_schema=ShopBenchDraftBlueprint,
        output_key="temp:active_blueprint",
        disallow_transfer_to_parent=True,
        disallow_transfer_to_peers=True,
    )
