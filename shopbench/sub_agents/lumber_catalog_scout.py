"""Parallel Scout #1: Lumber cut-list optimizer & MCP hardware catalog scout."""

from __future__ import annotations

from google.adk.agents import LlmAgent
from google.adk.tools import FunctionTool

from shopbench.config.settings import get_settings
from shopbench.prompts import LUMBER_SCOUT_INSTRUCTION
from shopbench.tools.catalog_toolset import build_hardware_catalog_tools
from shopbench.tools.cut_list_tools import calculate_lumber_cut_list


def create_lumber_and_catalog_scout_agent(*, use_mcp: bool | None = None) -> LlmAgent:
    """Create `lumber_and_catalog_scout_agent` routed to the low-latency Flash tier."""
    settings = get_settings()
    tools = [
        FunctionTool(calculate_lumber_cut_list),
        *build_hardware_catalog_tools(use_mcp=use_mcp),
    ]
    return LlmAgent(
        name="lumber_and_catalog_scout_agent",
        model=settings.fast_model,
        description=(
            "Computes optimized nominal-to-actual lumber cut lists with kerf allowance and "
            "queries the local MCP hardware catalog for grounded SKUs, finishes, and prices."
        ),
        instruction=LUMBER_SCOUT_INSTRUCTION,
        tools=tools,
        output_key="temp:lumber_scout_report",
    )
