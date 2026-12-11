"""Exit-loop approval tool with Pydantic v2 critique validation (Pillar 1, Criterion 3 & Pillar 3, Criterion 9)."""

from __future__ import annotations

from typing import Any

from google.adk.tools.tool_context import ToolContext
from pydantic import ValidationError

from shopbench.config.settings import get_settings
from shopbench.observability.tracing import traced_span
from shopbench.schemas import BuildSafetyCritiqueVerdict, ToolErrorResponse


def approve_build_blueprint(
    structural_safety_passed: bool,
    tool_feasibility_passed: bool,
    finish_suitability_passed: bool,
    budget_passed: bool,
    ppe_and_safety_passed: bool,
    computed_safety_factor: float,
    estimated_total_usd: float,
    critic_summary: str,
    tool_context: ToolContext | None = None,
) -> dict[str, Any]:
    """Approve a draft DIY blueprint and exit the refinement loop once all 5 safety checks pass.

    Purpose:
        Validates the 5-point ShopBench engineering critique using `BuildSafetyCritiqueVerdict`
        and sets `tool_context.actions.escalate = True` to exit `build_refinement_loop` ONLY
        when every safety, tool-fit, finish, budget, and PPE criterion passes.

    When to call:
        - Call from `build_safety_critic_agent` ONLY when all 5 checks (`structural_safety_passed`,
          `tool_feasibility_passed`, `finish_suitability_passed`, `budget_passed`, and
          `ppe_and_safety_passed`) are `True` AND `computed_safety_factor >= 2.0`.

    When NOT to call:
        - Do NOT call if ANY of the 5 checks failed (e.g., indoor polyurethane used outdoors,
          safety factor < 2.0, unaddressed missing table saw, over budget, or missing PPE).
          Instead, return detailed revision instructions in text so `shop_designer_agent` fixes
          the draft on the next loop iteration.

    Args:
        structural_safety_passed: `True` when safety factor >= 2.0x and shelf sag <= L/360.
        tool_feasibility_passed: `True` when all cuts/joints match owned tools or include
            `SVC-PANEL-SAW-CUT` store cuts / drill-compatible jigs.
        finish_suitability_passed: `True` when the finish matches indoor/outdoor UV exposure
            and food/soil safety requirements.
        budget_passed: `True` when total BOM cost respects the maker's stated budget (or when
            an explicit budget-feasible alternative was presented for an impossible request).
        ppe_and_safety_passed: `True` when eye protection, dust mask/respirator, clamping,
            and stud-verification steps are explicitly included.
        computed_safety_factor: Verified structural safety factor (`>= 2.0` required).
        estimated_total_usd: Verified pre-tax BOM total in USD (`0.0` to `10000.0`).
        critic_summary: Concise engineering sign-off summary (`10` to `1000` chars).

    Returns:
        Dictionary with `status='approved'` and `loop_exited=True` when all checks pass,
        or a guided `ToolErrorResponse` listing failing checks if invoked prematurely.
    """
    with traced_span(
        "shopbench.tools.approve_build_blueprint",
        {
            "shopbench.safety_factor": computed_safety_factor,
            "shopbench.estimated_total_usd": estimated_total_usd,
        },
    ):
        try:
            verdict = BuildSafetyCritiqueVerdict(
                structural_safety_passed=structural_safety_passed,
                tool_feasibility_passed=tool_feasibility_passed,
                finish_suitability_passed=finish_suitability_passed,
                budget_passed=budget_passed,
                ppe_and_safety_passed=ppe_and_safety_passed,
                computed_safety_factor=computed_safety_factor,
                estimated_total_usd=estimated_total_usd,
                critic_summary=critic_summary,
            )
        except ValidationError as exc:
            return ToolErrorResponse(
                error_code="CRITIQUE_VERDICT_VALIDATION_ERROR",
                message=f"Invalid critique verdict fields: {exc.errors()[0]['msg']}",
                recovery_hint="Provide valid booleans for all 5 checks, positive safety factor, and a >=10-char summary.",
                valid_options=["computed_safety_factor >= 2.0"],
            ).model_dump()

        failed_checks: list[str] = []
        min_sf = get_settings().min_structural_safety_factor
        if not verdict.structural_safety_passed or verdict.computed_safety_factor < min_sf:
            failed_checks.append(
                f"structural_safety (safety_factor={verdict.computed_safety_factor:.2f}x, requires >= {min_sf:.1f}x)"
            )
        if not verdict.tool_feasibility_passed:
            failed_checks.append("tool_feasibility")
        if not verdict.finish_suitability_passed:
            failed_checks.append("finish_suitability")
        if not verdict.budget_passed:
            failed_checks.append("budget")
        if not verdict.ppe_and_safety_passed:
            failed_checks.append("ppe_and_safety")

        if failed_checks:
            return ToolErrorResponse(
                error_code="BLUEPRINT_CHECKS_INCOMPLETE",
                message=f"Cannot approve blueprint; failing checks: {', '.join(failed_checks)}.",
                recovery_hint=(
                    "Do not call `approve_build_blueprint` yet—write concrete revision instructions "
                    "for `shop_designer_agent` to resolve every failing check in the next iteration."
                ),
                valid_options=["All 5 safety/feasibility checks must be True and safety_factor >= 2.0"],
            ).model_dump()

        if tool_context is not None:
            tool_context.state["temp:critic_feedback"] = f"APPROVED: {verdict.critic_summary}"
            tool_context.actions.escalate = True

        return {
            "status": "approved",
            "loop_exited": True,
            "verdict": verdict.model_dump(),
        }
