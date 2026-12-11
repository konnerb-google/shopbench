"""Strict Pydantic v2 schemas for ShopBench tools and structured agent outputs.

Design Notes (ADK Compatibility Rule — Pillar 1, Criterion 3):
- `ShopBenchDraftBlueprint` and `ShopBenchBlueprint` are attached via `output_schema`
  ONLY on tool-free `LlmAgent`s (`shop_designer_agent` and `blueprint_presenter_agent`)
  to prevent `output_schema cannot co-exist with tools` errors across ADK versions.
- Tool-calling agents validate inputs and outputs via strict Pydantic models inside
  each FunctionTool (`CutListInput`, `StructuralAuditInput`, `BuildSafetyCritiqueVerdict`,
  `HardwarePickupCartRequest`, etc.).
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

WallSubstrate = Literal[
    "drywall_with_studs",
    "hollow_drywall",
    "brick_masonry",
    "concrete",
    "freestanding",
]

EnvironmentExposure = Literal["indoor", "outdoor", "both"]
SkillLevel = Literal["beginner", "intermediate", "advanced"]
UnitSystem = Literal["imperial", "metric"]


class ToolErrorResponse(BaseModel):
    """Standardized guided error payload returned instead of raising exceptions."""

    model_config = ConfigDict(extra="forbid")

    status: Literal["error"] = Field(
        default="error",
        description="Indicates a recoverable domain or validation error.",
    )
    error_code: str = Field(
        ...,
        min_length=3,
        description="Machine-readable uppercase error code (e.g., IMPLAUSIBLE_DIMENSIONS).",
    )
    message: str = Field(
        ...,
        min_length=5,
        description="Clear human- and LLM-readable explanation of what went wrong.",
    )
    recovery_hint: str = Field(
        ...,
        min_length=5,
        description="Actionable step the agent should take next to recover gracefully.",
    )
    valid_options: list[str] = Field(
        default_factory=list,
        description="Concrete valid parameter values or practical alternatives.",
    )


class RequestedPieceSpec(BaseModel):
    """A single finished wood part needed for the DIY build."""

    model_config = ConfigDict(extra="forbid")

    part_name: str = Field(
        ...,
        min_length=1,
        max_length=80,
        description="Descriptive name of the finished part (e.g., 'Floating Shelf Top', 'Wall Cleat').",
    )
    nominal_stock: str = Field(
        ...,
        min_length=2,
        max_length=32,
        description="Nominal lumber or sheet callout (e.g., '1x10', '2x4', '2x6', '4x4', '3/4_plywood').",
    )
    length_in: float = Field(
        ...,
        gt=0.5,
        le=192.0,
        description="Finished cut length of each piece in inches (0.5 to 192.0 in).",
    )
    width_in: float | None = Field(
        default=None,
        gt=0.5,
        le=60.0,
        description="Optional finished width in inches (required when ripping sheet goods).",
    )
    quantity: int = Field(
        ...,
        ge=1,
        le=100,
        description="Number of identical pieces required.",
    )


class CutListInput(BaseModel):
    """Validated input schema for `calculate_lumber_cut_list`."""

    model_config = ConfigDict(extra="forbid")

    project_name: str = Field(
        ...,
        min_length=2,
        max_length=120,
        description="Short name of the DIY project being engineered.",
    )
    pieces: list[RequestedPieceSpec] = Field(
        ...,
        min_length=1,
        max_length=30,
        description="List of finished wood components required for the build.",
    )
    stock_length_in: float = Field(
        default=96.0,
        ge=24.0,
        le=192.0,
        description="Standard store board/sheet length in inches (default 96.0 for 8-ft stock).",
    )
    saw_kerf_in: float = Field(
        default=0.125,
        ge=0.04,
        le=0.25,
        description="Saw blade kerf thickness lost per cut in inches (default 0.125 in = 1/8 in).",
    )


class StockBoardAllocation(BaseModel):
    """Cut allocation on a single purchased stock board or panel strip."""

    model_config = ConfigDict(extra="forbid")

    board_index: int = Field(..., ge=1, description="1-based index of the purchased stock board.")
    nominal_stock: str = Field(..., description="Nominal lumber designation (e.g., '1x10', '2x4').")
    actual_cross_section_in: str = Field(
        ...,
        description="True dressed cross-section in inches (e.g., '0.75\" x 9.25\"' for 1x10).",
    )
    stock_length_in: float = Field(..., gt=0, description="Purchased board length in inches.")
    assigned_cuts: list[str] = Field(
        ...,
        description="Ordered cuts placed on this stock board with part labels and lengths.",
    )
    used_length_with_kerf_in: float = Field(
        ...,
        ge=0,
        description="Total inches consumed by parts plus saw kerf allowances.",
    )
    offcut_remaining_in: float = Field(
        ...,
        ge=0,
        description="Usable leftover offcut length in inches.",
    )


class CutListPlan(BaseModel):
    """Optimized waste-minimized lumber cut list output."""

    model_config = ConfigDict(extra="forbid")

    status: Literal["success"] = "success"
    project_name: str = Field(..., description="Project title.")
    saw_kerf_in: float = Field(..., description="Blade kerf applied per cut in inches.")
    nominal_to_actual_notes: list[str] = Field(
        ...,
        description="Explicit reminders mapping nominal callouts to actual dressed dimensions.",
    )
    boards_to_buy_by_stock: dict[str, int] = Field(
        ...,
        description="Count of full stock boards/panels required per nominal size.",
    )
    board_allocations: list[StockBoardAllocation] = Field(
        ...,
        description="First-fit-decreasing cut layout across each stock board.",
    )
    total_cuts_count: int = Field(..., ge=0, description="Total saw cuts required across the build.")
    total_linear_feet: float = Field(..., ge=0, description="Total purchased linear feet.")
    total_board_feet: float = Field(..., ge=0, description="Total nominal board feet.")
    waste_percentage: float = Field(
        ...,
        ge=0.0,
        le=100.0,
        description="Percentage of purchased stock lost to kerf and offcuts.",
    )


class StructuralAuditInput(BaseModel):
    """Validated input schema for `audit_structural_load_and_fasteners`."""

    model_config = ConfigDict(extra="forbid")

    span_inches: float = Field(
        ...,
        gt=4.0,
        le=96.0,
        description="Unsupported horizontal span between brackets/studs/legs in inches (4 to 96 in).",
    )
    depth_inches: float = Field(
        ...,
        gt=2.0,
        le=48.0,
        description="Front-to-back shelf or tabletop depth in inches (2 to 48 in).",
    )
    thickness_inches: float = Field(
        ...,
        gt=0.35,
        le=6.0,
        description="Actual material thickness supporting the load in inches (e.g., 0.75 for 1x, 1.5 for 2x).",
    )
    wood_species: str = Field(
        ...,
        min_length=2,
        description="Wood species or panel type (pine, cedar, baltic_birch_plywood, white_oak, maple, walnut, douglas_fir).",
    )
    expected_load_lbs: float = Field(
        ...,
        gt=1.0,
        le=1200.0,
        description="Total expected static load in pounds (lbs).",
    )
    wall_substrate: WallSubstrate = Field(
        ...,
        description="Mounting surface type or 'freestanding' for floor-supported builds.",
    )
    is_cantilever_floating: bool = Field(
        default=False,
        description="True when mounted as a bracketless/concealed floating shelf creating wall pull-out torque.",
    )
    stud_count_engaged: int = Field(
        default=2,
        ge=0,
        le=10,
        description="Number of wall studs or anchor points engaged across the span.",
    )


class StructuralAuditResult(BaseModel):
    """Output schema for `audit_structural_load_and_fasteners`."""

    model_config = ConfigDict(extra="forbid")

    status: Literal["success"] = "success"
    passes_safety_audit: bool = Field(
        ...,
        description="True only when safety_factor >= 2.0 AND sag stays within industry L/360 limits.",
    )
    estimated_center_sag_in: float = Field(
        ...,
        ge=0.0,
        description="Predicted mid-span deflection in inches under expected load.",
    )
    max_allowable_sag_in: float = Field(
        ...,
        gt=0.0,
        description="Maximum acceptable sag in inches (span / 360 rule of thumb).",
    )
    estimated_max_safe_load_lbs: float = Field(
        ...,
        ge=0.0,
        description="Safe working capacity in lbs limited by wood stiffness and wall anchors.",
    )
    safety_factor: float = Field(
        ...,
        ge=0.0,
        description="Computed structural safety factor (requires >= 2.0x to pass).",
    )
    prescribed_fasteners: list[str] = Field(
        ...,
        description="Exact screw/lag/anchor specifications and catalog SKUs for the substrate.",
    )
    engineering_warnings: list[str] = Field(
        default_factory=list,
        description="Specific structural remediation steps if safety_factor < 2.0 or sag is excessive.",
    )


class HardwareCatalogQuery(BaseModel):
    """Input schema for MCP and fallback hardware catalog searches."""

    model_config = ConfigDict(extra="forbid")

    query: str = Field(
        default="",
        max_length=100,
        description="Free-text keyword such as 'cedar', '1x10', 'floating bracket', 'tung oil', or 'walnut'.",
    )
    category: str | None = Field(
        default=None,
        description="Optional category filter (dimensional_lumber, sheet_goods, hardwood, fasteners_and_anchors, adhesives_and_finishes, accessories, ppe_and_safety, store_services).",
    )
    indoor_or_outdoor: EnvironmentExposure | None = Field(
        default=None,
        description="Filter items safe for 'indoor' or 'outdoor' exposure.",
    )
    max_unit_price_usd: float | None = Field(
        default=None,
        gt=0.0,
        le=5000.0,
        description="Maximum acceptable unit price in USD.",
    )
    food_safe_only: bool = Field(
        default=False,
        description="When True, returns only untreated/food-contact-safe items.",
    )


class WorkshopProfileInput(BaseModel):
    """Validated input schema for `recall_maker_workshop_profile`."""

    model_config = ConfigDict(extra="forbid")

    newly_mentioned_tools: list[str] = Field(
        default_factory=list,
        max_length=50,
        description="Optional newly mentioned tools to merge into the maker's shop inventory.",
    )
    skill_level: SkillLevel | None = Field(
        default=None,
        description="Optional woodworking skill level ('beginner', 'intermediate', 'advanced').",
    )
    workspace_type: str | None = Field(
        default=None,
        max_length=80,
        description="Optional workspace environment (e.g., 'apartment_balcony', 'garage_shop').",
    )
    preferred_units: UnitSystem | None = Field(
        default=None,
        description="Optional measurement unit preference ('imperial' or 'metric').",
    )


class WorkshopProfileOutput(BaseModel):
    """Validated output schema for `recall_maker_workshop_profile`."""

    model_config = ConfigDict(extra="forbid")

    status: Literal["success"] = "success"
    user_id: str = Field(..., min_length=1)
    found_existing_profile: bool = Field(...)
    owned_tools: list[str] = Field(default_factory=list)
    skill_level: SkillLevel = Field(default="beginner")
    workspace_type: str = Field(default="unspecified")
    preferred_units: UnitSystem = Field(default="imperial")
    safety_notes: list[str] = Field(default_factory=list)


class ToolCompatibilityResult(BaseModel):
    """Output schema for `check_project_tool_compatibility`."""

    model_config = ConfigDict(extra="forbid")

    status: Literal["success"] = "success"
    fully_compatible_as_is: bool = Field(
        ...,
        description="True if the maker owns every power/hand tool needed without workarounds.",
    )
    feasible_with_workarounds: bool = Field(
        ...,
        description="True when missing power tools can be cleanly replaced by store cuts or simple jigs.",
    )
    owned_tools_matched: list[str] = Field(
        ...,
        description="Normalized tools in the maker's inventory relevant to this build.",
    )
    missing_ideal_tools: list[str] = Field(
        ...,
        description="Ideal shop tools the maker does not own.",
    )
    prescribed_workarounds: list[str] = Field(
        ...,
        description="Concrete step-by-step workarounds (e.g., SVC-PANEL-SAW-CUT store cuts, dowel kit).",
    )
    estimated_store_cut_count: int = Field(
        default=0,
        ge=0,
        description="Recommended number of hardware-store precision cuts to add to the BOM.",
    )


class BuildSafetyCritiqueVerdict(BaseModel):
    """Strict 5-point safety & feasibility verdict validated by `approve_build_blueprint`."""

    model_config = ConfigDict(extra="forbid")

    structural_safety_passed: bool = Field(
        ...,
        description="Check (a): Safety factor >= 2.0x and shelf/span sag within L/360.",
    )
    tool_feasibility_passed: bool = Field(
        ...,
        description="Check (b): Every cut/joint achievable with owned tools or explicit store cuts.",
    )
    finish_suitability_passed: bool = Field(
        ...,
        description="Check (c): Finish matches indoor/outdoor UV and food/soil contact needs.",
    )
    budget_passed: bool = Field(
        ...,
        description="Check (d): Total estimated BOM cost fits within the user's stated budget (or budget was open).",
    )
    ppe_and_safety_passed: bool = Field(
        ...,
        description="Check (e): Explicit PPE (eye/dust/hearing) and safe clamping/stud-finding steps included.",
    )
    computed_safety_factor: float = Field(
        ...,
        ge=0.0,
        le=50.0,
        description="Verified structural safety factor from the audit.",
    )
    estimated_total_usd: float = Field(
        ...,
        ge=0.0,
        le=10000.0,
        description="Verified pre-tax BOM total in USD.",
    )
    critic_summary: str = Field(
        ...,
        min_length=10,
        max_length=1000,
        description="Concise summary of why all 5 checks passed.",
    )


class BillOfMaterialsItem(BaseModel):
    """Single grounded line item in a ShopBench Bill of Materials."""

    model_config = ConfigDict(extra="forbid")

    sku: str = Field(..., min_length=3, description="Exact catalog SKU from hardware_catalog.json.")
    item_name: str = Field(..., min_length=3, description="Catalog item display name.")
    quantity: int = Field(..., ge=1, le=200, description="Quantity to purchase.")
    unit_price_usd: float = Field(..., ge=0.0, description="Catalog unit price in USD.")
    line_total_usd: float = Field(..., ge=0.0, description="Extended line price (quantity * unit_price_usd).")
    purpose: str = Field(..., min_length=3, description="Role of this item in the build.")


class CutListEntrySummary(BaseModel):
    """Human-friendly nominal-vs-actual cut instruction for the build sheet."""

    model_config = ConfigDict(extra="forbid")

    part_name: str = Field(..., description="Component name (e.g., 'Shelf Box Top Skin').")
    nominal_callout: str = Field(..., description="Store label (e.g., '1x10x8ft Select Pine').")
    actual_dimensions_in: str = Field(
        ...,
        description="True finished dimensions in inches (e.g., '0.75\" x 9.25\" x 36.0\"').",
    )
    quantity: int = Field(..., ge=1, description="Number of pieces.")
    cut_method: str = Field(
        ...,
        description="How the maker executes this cut (e.g., 'Hardware Store Panel Saw Cut' or 'Hand Saw + Clamped Guide').",
    )


class ShopBenchDraftBlueprint(BaseModel):
    """Structured draft produced by tool-free `shop_designer_agent` inside the refinement loop."""

    model_config = ConfigDict(extra="forbid")

    project_title: str = Field(..., description="Descriptive title of the DIY project.")
    environment_use: EnvironmentExposure = Field(
        ...,
        description="Whether this project lives indoors, outdoors, or covered indoor/outdoor.",
    )
    target_budget_usd: float | None = Field(
        default=None,
        description="User's stated budget cap in USD, if provided.",
    )
    estimated_subtotal_usd: float = Field(
        ...,
        ge=0.0,
        description="Sum of all grounded BOM items in USD before tax.",
    )
    structural_safety_factor: float = Field(
        ...,
        ge=0.0,
        description="Calculated structural load safety factor (must be >= 2.0).",
    )
    estimated_sag_in: float = Field(
        ...,
        ge=0.0,
        description="Predicted center deflection in inches.",
    )
    wall_substrate_and_anchors: str = Field(
        ...,
        description="Wall/floor mounting strategy and exact anchor/screw callouts.",
    )
    tool_strategy_summary: str = Field(
        ...,
        description="How the build matches the user's owned tools plus any store-cut workarounds.",
    )
    finish_recommendation: str = Field(
        ...,
        description="Selected protective finish SKU and why it suits indoor/outdoor/food-contact needs.",
    )
    ppe_and_safety_checklist: list[str] = Field(
        ...,
        min_length=2,
        description="Mandatory PPE and shop-safety precautions for this build.",
    )
    cut_list: list[CutListEntrySummary] = Field(
        ...,
        min_length=1,
        description="Complete nominal-vs-actual cut list.",
    )
    bill_of_materials: list[BillOfMaterialsItem] = Field(
        ...,
        min_length=1,
        description="Grounded Bill of Materials referencing real catalog SKUs.",
    )
    build_steps: list[str] = Field(
        ...,
        min_length=3,
        description="Numbered, beginner-clear assembly and finishing sequence.",
    )


class ShopBenchBlueprint(BaseModel):
    """Final polished build sheet emitted by tool-free `blueprint_presenter_agent`."""

    model_config = ConfigDict(extra="forbid")

    project_title: str = Field(..., description="Polished title of the engineered DIY build.")
    veteran_foreman_intro: str = Field(
        ...,
        description="Warm, practical ShopBench foreman summary of the design and key gotchas avoided.",
    )
    nominal_vs_actual_watchouts: list[str] = Field(
        ...,
        min_length=1,
        description="Explicit lumber dimension traps solved for the maker.",
    )
    structural_and_anchor_summary: str = Field(
        ...,
        description="Verified load capacity, safety factor (>= 2.0x), sag, and wall anchor schedule.",
    )
    tool_fit_and_workarounds: str = Field(
        ...,
        description="Owned tools leveraged and store-cut / jig workarounds included.",
    )
    finish_and_exposure_plan: str = Field(
        ...,
        description="Selected indoor/outdoor/food-safe finish and application notes.",
    )
    ppe_checklist: list[str] = Field(
        ...,
        min_length=2,
        description="Required PPE items and shop safety rules.",
    )
    cut_list: list[CutListEntrySummary] = Field(
        ...,
        min_length=1,
        description="Finalized cut schedule with actual vs. nominal dimensions.",
    )
    bill_of_materials: list[BillOfMaterialsItem] = Field(
        ...,
        min_length=1,
        description="Complete itemized Bill of Materials with catalog SKUs and prices.",
    )
    step_by_step_plan: list[str] = Field(
        ...,
        min_length=3,
        description="Ordered step-by-step build, mounting, and finishing instructions.",
    )
    estimated_build_time_hours: float = Field(
        ...,
        gt=0.25,
        le=200.0,
        description="Realistic weekend build time estimate in hours (excluding finish cure time).",
    )
    subtotal_usd: float = Field(..., ge=0.0, description="Pre-tax BOM subtotal in USD.")
    estimated_tax_usd: float = Field(..., ge=0.0, description="Estimated local sales tax in USD.")
    estimated_total_usd: float = Field(..., ge=0.0, description="Total estimated cost including tax in USD.")
    pickup_cart_offer: str = Field(
        ...,
        description="Clear invitation offering to reserve the itemized lumber & store-cut cart (noting explicit approval is required before placing any reservation).",
    )


class CartLineItemInput(BaseModel):
    """Single item requested for a hardware store pickup cart reservation."""

    model_config = ConfigDict(extra="forbid")

    sku: str = Field(..., min_length=3, description="Exact catalog SKU.")
    quantity: int = Field(..., ge=1, le=200, description="Units to reserve.")


class HardwarePickupCartRequest(BaseModel):
    """Validated input schema for HITL `reserve_hardware_pickup_cart`."""

    model_config = ConfigDict(extra="forbid")

    project_title: str = Field(..., min_length=2, max_length=120, description="Project label for pickup tag.")
    items: list[CartLineItemInput] = Field(
        ...,
        min_length=1,
        max_length=50,
        description="Catalog SKUs and quantities to hold at the lumber desk.",
    )
    store_cut_instructions: list[str] = Field(
        default_factory=list,
        description="Exact cut lengths requested for `SVC-PANEL-SAW-CUT` at the store saw.",
    )
    project_environment: EnvironmentExposure = Field(
        default="indoor",
        description="Project exposure ('indoor', 'outdoor', or 'both') used for policy validation.",
    )
    preferred_pickup_window: str = Field(
        default="Saturday 9:00 AM - 12:00 PM",
        max_length=80,
        description="Requested local store pickup window.",
    )
