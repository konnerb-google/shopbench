"""Deterministic unit tests for ShopBench domain math, schemas, docstrings, and HITL tools."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from shopbench.mcp_server.hardware_catalog_mcp import (
    get_hardware_sku_details,
    search_hardware_and_lumber_catalog,
)
from shopbench.tools import (
    approve_build_blueprint,
    audit_structural_load_and_fasteners,
    calculate_lumber_cut_list,
    check_project_tool_compatibility,
    recall_maker_workshop_profile,
    reserve_hardware_pickup_cart,
    reserve_hardware_pickup_cart_tool,
)


@dataclass
class _DummyActions:
    escalate: bool = False


@dataclass
class _DummyConfirmation:
    confirmed: bool


@dataclass
class _FakeToolContext:
    user_id: str = "test_maker"
    state: dict[str, Any] = field(default_factory=dict)
    actions: _DummyActions = field(default_factory=_DummyActions)
    tool_confirmation: _DummyConfirmation | None = None
    confirmation_requests: list[dict[str, Any]] = field(default_factory=list)

    def request_confirmation(self, *, hint: str = "", payload: Any = None) -> None:
        self.confirmation_requests.append({"hint": hint, "payload": payload})


def test_every_tool_has_comprehensive_google_style_docstring() -> None:
    tool_functions = [
        calculate_lumber_cut_list,
        audit_structural_load_and_fasteners,
        check_project_tool_compatibility,
        recall_maker_workshop_profile,
        approve_build_blueprint,
        reserve_hardware_pickup_cart,
        search_hardware_and_lumber_catalog,
        get_hardware_sku_details,
    ]
    for fn in tool_functions:
        doc = fn.__doc__ or ""
        assert len(doc) >= 300, f"{fn.__name__} docstring too short"
        assert "Purpose:" in doc, f"{fn.__name__} missing Purpose section"
        assert "When to call:" in doc, f"{fn.__name__} missing When to call section"
        assert "When NOT to call:" in doc, f"{fn.__name__} missing When NOT to call section"
        assert "Args:" in doc, f"{fn.__name__} missing Args section"
        assert "Returns:" in doc, f"{fn.__name__} missing Returns section"


def test_calculate_lumber_cut_list_nominal_vs_actual_and_kerf_packing() -> None:
    plan = calculate_lumber_cut_list(
        project_name="Two 36-in Floating Bookshelves",
        pieces=[
            {"part_name": "Shelf Plank", "nominal_stock": "1x10", "length_in": 36.0, "quantity": 2},
            {"part_name": "Wall Cleat", "nominal_stock": "2x4", "length_in": 34.0, "quantity": 2},
        ],
        stock_length_in=96.0,
        saw_kerf_in=0.125,
    )
    assert plan["status"] == "success"
    # Two 36" planks + kerf fit on ONE 96" 1x10 board; two 34" cleats fit on ONE 96" 2x4!
    assert plan["boards_to_buy_by_stock"] == {"1x10": 1, "2x4": 1}
    assert any('0.75" thick x 9.25" wide' in note for note in plan["nominal_to_actual_notes"])
    assert any('1.5" thick x 3.5" wide' in note for note in plan["nominal_to_actual_notes"])
    assert plan["total_linear_feet"] == 16.0
    assert 0.0 < plan["waste_percentage"] < 30.0
    # Verify kerf deduction: two 36" cuts on 96" board use 72.25" leaving 23.75"
    shelf_board = next(b for b in plan["board_allocations"] if b["nominal_stock"] == "1x10")
    assert shelf_board["used_length_with_kerf_in"] == 72.25
    assert shelf_board["offcut_remaining_in"] == 23.75


def test_calculate_lumber_cut_list_guided_errors_never_raise() -> None:
    # 500-foot shelf span (6000 inches)
    oversized = calculate_lumber_cut_list(
        project_name="Impossible Span",
        pieces=[{"part_name": "Mega Shelf", "nominal_stock": "1x10", "length_in": 6000.0, "quantity": 1}],
    )
    assert oversized["status"] == "error"
    assert oversized["error_code"] == "PIECE_EXCEEDS_STOCK_LENGTH"
    assert "inches instead of feet" in oversized["recovery_hint"]
    assert len(oversized["valid_options"]) >= 3

    # Negative board length
    negative = calculate_lumber_cut_list(
        project_name="Bad Width",
        pieces=[{"part_name": "Shelf", "nominal_stock": "2x4", "length_in": -6.0, "quantity": 1}],
    )
    assert negative["status"] == "error"
    assert negative["error_code"] == "IMPLAUSIBLE_NEGATIVE_OR_ZERO_DIMENSION"

    # Unknown lumber stock
    unknown = calculate_lumber_cut_list(
        project_name="Bad Stock",
        pieces=[{"part_name": "Shelf", "nominal_stock": "9x19_unobtainium", "length_in": 24.0, "quantity": 1}],
    )
    assert unknown["status"] == "error"
    assert unknown["error_code"] == "UNKNOWN_NOMINAL_LUMBER_SIZE"


def test_structural_audit_passes_stud_mounted_shelf_and_flags_hollow_drywall() -> None:
    # Safe 36" 1.5"-thick shelf on 3 wall studs holding 60 lbs
    safe_res = audit_structural_load_and_fasteners(
        span_inches=36.0,
        depth_inches=9.25,
        thickness_inches=1.5,
        wood_species="pine",
        expected_load_lbs=60.0,
        wall_substrate="drywall_with_studs",
        is_cantilever_floating=True,
        stud_count_engaged=2,
    )
    assert safe_res["status"] == "success"
    assert safe_res["passes_safety_audit"] is True
    assert safe_res["safety_factor"] >= 2.0
    assert safe_res["estimated_center_sag_in"] <= safe_res["max_allowable_sag_in"]
    assert any("HDW-LAG-516X35-10PK" in f for f in safe_res["prescribed_fasteners"])

    # Unsafe cantilevered 60-lb floating shelf on hollow drywall
    hollow_res = audit_structural_load_and_fasteners(
        span_inches=36.0,
        depth_inches=9.25,
        thickness_inches=0.75,
        wood_species="pine",
        expected_load_lbs=60.0,
        wall_substrate="hollow_drywall",
        is_cantilever_floating=True,
        stud_count_engaged=0,
    )
    assert hollow_res["status"] == "success"
    assert hollow_res["passes_safety_audit"] is False
    assert hollow_res["safety_factor"] < 2.0
    assert any("Hollow 1/2\" drywall" in w for w in hollow_res["engineering_warnings"])


def test_structural_audit_guided_errors_on_500ft_span_and_bad_substrate() -> None:
    span_err = audit_structural_load_and_fasteners(
        span_inches=6000.0,
        depth_inches=9.25,
        thickness_inches=1.5,
        wood_species="walnut",
        expected_load_lbs=60.0,
        wall_substrate="drywall_with_studs",
    )
    assert span_err["status"] == "error"
    assert span_err["error_code"] == "IMPLAUSIBLE_UNSUPPORTED_SPAN"

    sub_err = audit_structural_load_and_fasteners(
        span_inches=36.0,
        depth_inches=9.25,
        thickness_inches=1.5,
        wood_species="pine",
        expected_load_lbs=50.0,
        wall_substrate="lath_and_cardboard",
    )
    assert sub_err["status"] == "error"
    assert sub_err["error_code"] == "UNSUPPORTED_WALL_SUBSTRATE"
    assert "drywall_with_studs" in sub_err["valid_options"]


def test_tool_compatibility_prescribes_store_cuts_for_drill_and_handsaw_maker() -> None:
    ctx = _FakeToolContext()
    res = check_project_tool_compatibility(
        required_operations=["crosscuts", "sheet_ripping", "concealed_joinery", "stud_and_pilot_drilling", "sanding"],
        owned_tools=["cordless drill", "hand saw"],
        estimated_board_crosscuts=4,
        estimated_sheet_rips=2,
        tool_context=ctx,  # type: ignore[arg-type]
    )
    assert res["status"] == "success"
    assert res["fully_compatible_as_is"] is False
    assert res["feasible_with_workarounds"] is True
    assert "cordless_drill" in res["owned_tools_matched"]
    assert "hand_saw" in res["owned_tools_matched"]
    assert res["estimated_store_cut_count"] >= 4
    assert any("SVC-PANEL-SAW-CUT" in w for w in res["prescribed_workarounds"])
    assert any("HDW-DOWEL-KIT-38" in w for w in res["prescribed_workarounds"])


def test_approve_build_blueprint_enforces_five_checks_and_escalates() -> None:
    ctx = _FakeToolContext()
    rejected = approve_build_blueprint(
        structural_safety_passed=True,
        tool_feasibility_passed=True,
        finish_suitability_passed=False,
        budget_passed=True,
        ppe_and_safety_passed=True,
        computed_safety_factor=2.4,
        estimated_total_usd=88.50,
        critic_summary="Indoor poly selected for outdoor cedar planter.",
        tool_context=ctx,  # type: ignore[arg-type]
    )
    assert rejected["status"] == "error"
    assert rejected["error_code"] == "BLUEPRINT_CHECKS_INCOMPLETE"
    assert ctx.actions.escalate is False

    approved = approve_build_blueprint(
        structural_safety_passed=True,
        tool_feasibility_passed=True,
        finish_suitability_passed=True,
        budget_passed=True,
        ppe_and_safety_passed=True,
        computed_safety_factor=3.1,
        estimated_total_usd=92.40,
        critic_summary="All 5 ShopBench engineering, tool-fit, finish, budget, and PPE checks passed.",
        tool_context=ctx,  # type: ignore[arg-type]
    )
    assert approved["status"] == "approved"
    assert approved["loop_exited"] is True
    assert ctx.actions.escalate is True


def test_hitl_reserve_hardware_pickup_cart_pause_cancel_and_confirm() -> None:
    requires_conf = getattr(
        reserve_hardware_pickup_cart_tool,
        "require_confirmation",
        getattr(reserve_hardware_pickup_cart_tool, "_require_confirmation", False),
    )
    assert requires_conf is True

    cart_items = [
        {"sku": "LBR-PINE-1X10-8", "quantity": 1},
        {"sku": "LBR-PINE-2X4-8", "quantity": 1},
        {"sku": "HDW-LAG-516X35-10PK", "quantity": 1},
        {"sku": "SVC-PANEL-SAW-CUT", "quantity": 2},
    ]

    # Step 1: Unconfirmed invocation triggers HITL pause & captures full quote
    pause_ctx = _FakeToolContext(tool_confirmation=None)
    paused = reserve_hardware_pickup_cart(
        project_title="36-in Floating Shelves",
        items=cart_items,
        store_cut_instructions=["Cut 1x10 into two 36-in planks"],
        project_environment="indoor",
        tool_context=pause_ctx,  # type: ignore[arg-type]
    )
    assert paused["status"] == "pending_confirmation"
    assert len(pause_ctx.confirmation_requests) == 1
    assert paused["quote"]["subtotal_usd"] == 43.65
    assert paused["quote"]["estimated_tax_usd"] == 3.60
    assert paused["quote"]["estimated_total_usd"] == 47.25

    # Step 2: Maker declines HITL confirmation -> clean cancellation
    cancel_ctx = _FakeToolContext(tool_confirmation=_DummyConfirmation(confirmed=False))
    cancelled = reserve_hardware_pickup_cart(
        project_title="36-in Floating Shelves",
        items=cart_items,
        tool_context=cancel_ctx,  # type: ignore[arg-type]
    )
    assert cancelled["status"] == "cancelled"

    # Step 3: Maker approves HITL confirmation -> deterministic reservation ID issued
    confirm_ctx = _FakeToolContext(tool_confirmation=_DummyConfirmation(confirmed=True))
    confirmed = reserve_hardware_pickup_cart(
        project_title="36-in Floating Shelves",
        items=cart_items,
        store_cut_instructions=["Cut 1x10 into two 36-in planks"],
        tool_context=confirm_ctx,  # type: ignore[arg-type]
    )
    assert confirmed["status"] == "confirmed"
    assert confirmed["reservation_id"].startswith("SB-PICKUP-")
    assert confirmed["estimated_total_usd"] == 47.25
