"""Structural shelf-sag, safety-factor, and wall-anchor engineering tool (Pillar 1, Criterion 2)."""

from __future__ import annotations

from typing import Any

from pydantic import ValidationError

from shopbench.config.settings import get_settings
from shopbench.observability.tracing import traced_span
from shopbench.schemas import StructuralAuditInput, StructuralAuditResult, ToolErrorResponse

# Wood engineering properties (USDA Forest Products Lab Wood Handbook averages, 12% MC):
# (Modulus of Elasticity E in psi, Modulus of Rupture MOR in psi)
SPECIES_MECHANICAL_PROPS: dict[str, tuple[float, float]] = {
    "pine": (1_230_000.0, 8_600.0),
    "white_pine": (1_230_000.0, 8_600.0),
    "pressure_treated_pine": (1_400_000.0, 9_800.0),
    "douglas_fir": (1_760_000.0, 12_400.0),
    "cedar": (1_110_000.0, 7_500.0),
    "western_red_cedar": (1_110_000.0, 7_500.0),
    "baltic_birch_plywood": (1_550_000.0, 10_200.0),
    "plywood": (1_450_000.0, 9_500.0),
    "white_oak": (1_780_000.0, 15_200.0),
    "oak": (1_780_000.0, 15_200.0),
    "maple": (1_830_000.0, 15_800.0),
    "walnut": (1_680_000.0, 14_600.0),
}

VALID_SUBSTRATES: tuple[str, ...] = (
    "drywall_with_studs",
    "hollow_drywall",
    "brick_masonry",
    "concrete",
    "freestanding",
)


def audit_structural_load_and_fasteners(
    span_inches: float,
    depth_inches: float,
    thickness_inches: float,
    wood_species: str,
    expected_load_lbs: float,
    wall_substrate: str,
    is_cantilever_floating: bool = False,
    stud_count_engaged: int = 2,
) -> dict[str, Any]:
    """Audit shelf/beam deflection (sag), structural safety factor, and wall anchor specs.

    Purpose:
        Applies Euler-Bernoulli uniform beam deflection (`delta = 5*W*L^3 / 384*E*I`),
        bending fiber stress limits, and wall-anchor shear/cantilever torque ratings to verify
        a minimum `2.0x` safety factor and `L/360` sag limit—prescribing grounded catalog
        fasteners for the exact wall substrate.

    When to call:
        - Call on every shelving, wall-mounted rack, desk, bench, or raised-bed build to verify
          the chosen wood species/thickness will not sag or rip anchors out of the wall.
        - Re-call whenever span, board thickness (`0.75"` vs `1.5"`), bracket count, or wall
          substrate changes.

    When NOT to call:
        - Do NOT call for load-bearing house walls, roof rafters, or structural building framing
          (ShopBench strictly refuses structural building modifications).

    Args:
        span_inches: Unsupported horizontal span between brackets, studs, or legs in inches
            (realistic DIY range: `4.0` to `96.0` inches).
        depth_inches: Front-to-back shelf or tabletop depth in inches (`2.0` to `48.0` inches).
        thickness_inches: Actual dressed material thickness resisting bending in inches
            (e.g., `0.75` for 1x boards, `0.71` for 3/4" Baltic birch plywood, `1.5` for 2x stock
            or a 2x2/2x4 internal floating-shelf cleat box).
        wood_species: Wood species or panel type: `'pine'`, `'cedar'`, `'douglas_fir'`,
            `'pressure_treated_pine'`, `'baltic_birch_plywood'`, `'white_oak'`, `'maple'`,
            or `'walnut'`.
        expected_load_lbs: Total anticipated static load in pounds (`1.0` to `1200.0` lbs;
            note hardcover books average `20–25 lbs` per linear foot).
        wall_substrate: Mounting substrate. Must be one of:
            `'drywall_with_studs'`, `'hollow_drywall'`, `'brick_masonry'`, `'concrete'`,
            or `'freestanding'`.
        is_cantilever_floating: `True` when mounted as a concealed floating shelf (no lower
            diagonal/L-bracket), which amplifies upper fastener pull-out torque with shelf depth.
        stud_count_engaged: Number of wall studs or masonry anchor clusters engaged (`0` to `10`,
            default `2` for a 32"–36" shelf spanning 16"-on-center framing).

    Returns:
        `StructuralAuditResult` dictionary containing `passes_safety_audit`,
        `estimated_center_sag_in`, `max_allowable_sag_in`, `estimated_max_safe_load_lbs`,
        `safety_factor`, `prescribed_fasteners`, and `engineering_warnings`; OR a guided
        `ToolErrorResponse` if spans/dimensions are implausible (e.g., `500 ft`) or the
        wall substrate is unsupported.
    """
    with traced_span(
        "shopbench.tools.audit_structural_load",
        {
            "shopbench.span_in": span_inches,
            "shopbench.thickness_in": thickness_inches,
            "shopbench.species": wood_species,
            "shopbench.substrate": wall_substrate,
        },
    ):
        # Guided recovery for implausible spans or negative dimensions
        if span_inches <= 0 or depth_inches <= 0 or thickness_inches <= 0 or expected_load_lbs <= 0:
            return ToolErrorResponse(
                error_code="IMPLAUSIBLE_NON_POSITIVE_STRUCTURAL_INPUT",
                message=(
                    f"Structural inputs must all be positive (received span={span_inches}\", "
                    f"depth={depth_inches}\", thickness={thickness_inches}\", load={expected_load_lbs} lbs)."
                ),
                recovery_hint="Clarify positive dimensions in inches and expected load in pounds with the maker.",
                valid_options=["span_inches: 16–72 in", "thickness_inches: 0.75 or 1.5 in"],
            ).model_dump()

        if span_inches > 96.0:
            return ToolErrorResponse(
                error_code="IMPLAUSIBLE_UNSUPPORTED_SPAN",
                message=(
                    f"Unsupported single wood span of {span_inches:.1f} inches "
                    f"({span_inches / 12.0:.1f} ft) exceeds safe DIY shelving/furniture limits (max 96\" = 8 ft, "
                    "and <= 36\"–48\" between brackets for heavy book loads)."
                ),
                recovery_hint=(
                    "Ask the maker if they meant inches or centimeters instead of feet, OR add "
                    "intermediate stud-mounted brackets every 16\"–32\" on center so each "
                    "unsupported span stays between 16\" and 48\"."
                ),
                valid_options=[
                    "16.0 in (single stud bay)",
                    "32.0 in (two 16-in OC stud bays)",
                    "36.0 in (standard bookshelf with 2–3 stud mounts)",
                    "48.0 in (with center stud bracket)",
                ],
            ).model_dump()

        norm_substrate = wall_substrate.strip().lower()
        if norm_substrate not in VALID_SUBSTRATES:
            return ToolErrorResponse(
                error_code="UNSUPPORTED_WALL_SUBSTRATE",
                message=f"Wall substrate '{wall_substrate}' is not recognized.",
                recovery_hint=(
                    "Ask the maker to confirm their wall type (wood studs behind drywall, "
                    "hollow drywall / metal studs, brick/masonry, concrete, or freestanding floor build) "
                    "and retry with one of `valid_options`."
                ),
                valid_options=list(VALID_SUBSTRATES),
            ).model_dump()

        norm_species = wood_species.strip().lower().replace(" ", "_").replace("-", "_")
        if norm_species not in SPECIES_MECHANICAL_PROPS:
            return ToolErrorResponse(
                error_code="UNKNOWN_WOOD_SPECIES",
                message=f"Wood species '{wood_species}' is not in the structural engineering table.",
                recovery_hint="Select a supported species from `valid_options`.",
                valid_options=sorted(SPECIES_MECHANICAL_PROPS.keys()),
            ).model_dump()

        try:
            validated = StructuralAuditInput(
                span_inches=span_inches,
                depth_inches=depth_inches,
                thickness_inches=thickness_inches,
                wood_species=norm_species,
                expected_load_lbs=expected_load_lbs,
                wall_substrate=norm_substrate,  # type: ignore[arg-type]
                is_cantilever_floating=is_cantilever_floating,
                stud_count_engaged=stud_count_engaged,
            )
        except ValidationError as exc:
            return ToolErrorResponse(
                error_code="STRUCTURAL_INPUT_OUT_OF_RANGE",
                message=f"Structural parameter out of bounds: {exc.errors()[0]['msg']}",
                recovery_hint="Keep span 4–96 in, depth 2–48 in, thickness 0.35–6.0 in, and load 1–1200 lbs.",
                valid_options=list(VALID_SUBSTRATES),
            ).model_dump()

        modulus_e, modulus_mor = SPECIES_MECHANICAL_PROPS[validated.wood_species]
        # Moment of inertia I = b * t^3 / 12 (in^4)
        inertia = (validated.depth_inches * (validated.thickness_inches**3)) / 12.0
        # Uniformly distributed simply-supported beam center deflection: 5 * W * L^3 / (384 * E * I)
        sag_in = (5.0 * validated.expected_load_lbs * (validated.span_inches**3)) / (
            384.0 * modulus_e * inertia
        )
        max_allowable_sag = validated.span_inches / 360.0

        # Bending ultimate load W_ult from MOR: sigma_max = (W * L / 8) * (t / 2) / I => W_ult = 8 * MOR * b * t^2 / (6 * L)
        wood_ultimate_load_lbs = (
            8.0 * modulus_mor * validated.depth_inches * (validated.thickness_inches**2)
        ) / (6.0 * validated.span_inches)

        # Anchor / substrate ultimate holding capacity (before applying 2.0x+ safety factor)
        effective_mounts = max(2, validated.stud_count_engaged)
        cantilever_leverage = (
            max(1.0, validated.depth_inches / 4.5) if validated.is_cantilever_floating else 1.0
        )

        prescribed_fasteners: list[str] = []
        warnings: list[str] = []

        if validated.wall_substrate == "drywall_with_studs":
            if validated.stud_count_engaged < 2:
                warnings.append(
                    "Engage at least 2 wood wall studs (typically 16\" on center) rather than single-point mounting."
                )
            raw_anchor_ult = (280.0 * max(1, validated.stud_count_engaged)) / cantilever_leverage
            if validated.is_cantilever_floating:
                prescribed_fasteners.extend(
                    [
                        "HDW-LAG-516X35-10PK: 5/16\" x 3-1/2\" Structural Washer-Head Stud Lag Screws (2 per stud through internal 2x4/2x2 cleat, pre-drilled 3/16\" into stud center)",
                        "HDW-FLTSHLF-BRKT-PAIR: Heavy-Duty Concealed Steel Floating Shelf Rod Bracket Pair (alternative 16\"-OC steel rod mount)",
                    ]
                )
            else:
                prescribed_fasteners.extend(
                    [
                        "HDW-LBRKT-8IN-PAIR: 8-in Heavy-Duty Matte Black Steel L-Brackets into studs",
                        "HDW-LAG-516X35-10PK: 5/16\" x 3-1/2\" Structural Stud Lag Screws",
                    ]
                )
        elif validated.wall_substrate == "hollow_drywall":
            # Hollow drywall toggles have strict pull-out limits, especially under cantilever torque!
            raw_anchor_ult = (90.0 if not validated.is_cantilever_floating else 35.0) / cantilever_leverage
            prescribed_fasteners.append(
                "HDW-TOGGLE-14-10PK: 1/4\"-20 Snap-Toggle Steel Channel Anchors (LIGHT LOADS ONLY)"
            )
            if validated.is_cantilever_floating or validated.expected_load_lbs > 30.0:
                warnings.append(
                    "CRITICAL SUBSTRATE WARNING: Hollow 1/2\" drywall cannot safely hold heavy "
                    "cantilevered book loads. Shift shelf position to hit wood studs (`drywall_with_studs`), "
                    "mount a continuous horizontal wood ledger spanning two studs, or switch to a "
                    "floor-supported `freestanding` bookcase."
                )
        elif validated.wall_substrate in {"brick_masonry", "concrete"}:
            raw_anchor_ult = (240.0 * effective_mounts) / cantilever_leverage
            prescribed_fasteners.append(
                "HDW-TAPCON-14X275-15PK: 1/4\" x 2-3/4\" Blue Climaseal Masonry Anchors (drill 3/16\" pilot hole into solid brick/concrete, never mortar joints)"
            )
            if validated.is_cantilever_floating:
                prescribed_fasteners.append(
                    "HDW-FLTSHLF-BRKT-PAIR: Heavy-Duty Concealed Steel Floating Shelf Rod Bracket Pair"
                )
        else:  # freestanding
            raw_anchor_ult = 1_600.0
            if validated.wood_species in {"cedar", "pressure_treated_pine"}:
                prescribed_fasteners.append(
                    "HDW-SCREW-EXT-30-75PK: #10 x 3\" 316 Stainless Exterior Deck & Cedar Planter Screws"
                )
            else:
                prescribed_fasteners.append(
                    "HDW-SCREW-INT-25-100PK: #8 x 2-1/2\" Star-Drive Wood Construction Screws + ADH-PVA-EXT-16OZ Waterproof Wood Glue"
                )

        governing_ultimate_lbs = min(wood_ultimate_load_lbs, raw_anchor_ult)
        safety_factor = governing_ultimate_lbs / validated.expected_load_lbs
        min_required_sf = get_settings().min_structural_safety_factor

        # Safe working load capped by BOTH safety_factor >= 2.0x AND L/360 sag limit
        load_at_sag_limit = (
            validated.expected_load_lbs * (max_allowable_sag / sag_in)
            if sag_in > 0
            else governing_ultimate_lbs / min_required_sf
        )
        max_safe_load_lbs = min(governing_ultimate_lbs / min_required_sf, load_at_sag_limit)

        if sag_in > max_allowable_sag:
            warnings.append(
                f"Predicted mid-span sag ({sag_in:.3f}\") exceeds L/360 limit ({max_allowable_sag:.3f}\"). "
                "Increase thickness to 1.5\" (2x stock or torsion-box cleat frame), add a front "
                "hardwood stiffening nosing, or add a center stud bracket."
            )
        if safety_factor < min_required_sf:
            warnings.append(
                f"Computed safety factor ({safety_factor:.2f}x) is below ShopBench's mandatory "
                f"{min_required_sf:.1f}x minimum. Engage additional wall studs, reduce cantilever "
                "depth, or add L-brackets."
            )

        passes = (safety_factor >= min_required_sf) and (sag_in <= max_allowable_sag)
        return StructuralAuditResult(
            passes_safety_audit=passes,
            estimated_center_sag_in=round(sag_in, 4),
            max_allowable_sag_in=round(max_allowable_sag, 4),
            estimated_max_safe_load_lbs=round(max_safe_load_lbs, 1),
            safety_factor=round(safety_factor, 2),
            prescribed_fasteners=prescribed_fasteners,
            engineering_warnings=warnings,
        ).model_dump()
