"""Loop Stage #2: 5-point safety, tool-feasibility, finish, budget, and PPE critic."""

from __future__ import annotations

from google.adk.agents import LlmAgent
from google.adk.tools import FunctionTool

from shopbench.config.settings import get_settings
from shopbench.prompts import BUILD_SAFETY_CRITIC_INSTRUCTION
from shopbench.tools.critique_tools import approve_build_blueprint


def create_build_safety_critic_agent() -> LlmAgent:
    """Create `build_safety_critic_agent` on the Pro reasoning tier using `approve_build_blueprint`.

    Intentionally omits `output_schema` on this tool-calling agent (ADK compatibility rule) and
    instead enforces strict Pydantic v2 validation via `BuildSafetyCritiqueVerdict` inside
    `approve_build_blueprint`.
    """
    settings = get_settings()
    return LlmAgent(
        name="build_safety_critic_agent",
        model=settings.reasoning_model,
        description=(
            "Audits the draft blueprint against 5 strict checks (safety factor >=2.0x, owned-tool "
            "feasibility, indoor/outdoor/food-safe finish match, budget, and PPE) and exits the "
            "refinement loop via approve_build_blueprint once all pass."
        ),
        instruction=BUILD_SAFETY_CRITIC_INSTRUCTION,
        tools=[FunctionTool(approve_build_blueprint)],
        output_key="temp:critic_feedback",
        disallow_transfer_to_parent=True,
        disallow_transfer_to_peers=True,
    )
