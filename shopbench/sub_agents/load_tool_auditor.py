"""Parallel Scout #2: Structural load/sag auditor & workshop tool-compatibility specialist."""

from __future__ import annotations

from google.adk.agents import LlmAgent
from google.adk.tools import FunctionTool

from shopbench.config.settings import get_settings
from shopbench.prompts import LOAD_TOOL_AUDITOR_INSTRUCTION
from shopbench.tools.structural_tools import audit_structural_load_and_fasteners
from shopbench.tools.tool_compatibility import check_project_tool_compatibility
from shopbench.tools.workshop_memory_tools import recall_maker_workshop_profile


def create_load_and_tool_auditor_agent() -> LlmAgent:
    """Create `load_and_tool_auditor_agent` routed to the low-latency Flash tier."""
    settings = get_settings()
    return LlmAgent(
        name="load_and_tool_auditor_agent",
        model=settings.fast_model,
        description=(
            "Recalls the maker's owned workshop tools, audits shelf/span deflection and >=2.0x "
            "structural safety factors, prescribes substrate anchors, and maps tool workarounds."
        ),
        instruction=LOAD_TOOL_AUDITOR_INSTRUCTION,
        tools=[
            FunctionTool(recall_maker_workshop_profile),
            FunctionTool(audit_structural_load_and_fasteners),
            FunctionTool(check_project_tool_compatibility),
        ],
        output_key="temp:load_tool_audit_report",
    )
