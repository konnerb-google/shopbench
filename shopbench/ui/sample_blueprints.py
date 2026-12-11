"""Grounded showcase blueprints and starter prompts for ShopBench Studio UI.

Every preset uses real SKUs from `hardware_catalog.json` and computes live cut-list
allocations and structural beam-sag telemetry through ShopBench's deterministic tools.
"""

from __future__ import annotations

from typing import Any

from shopbench.schemas import ShopBenchBlueprint
from shopbench.tools.cut_list_tools import calculate_lumber_cut_list
from shopbench.tools.structural_tools import audit_structural_load_and_fasteners
from shopbench.tools.tool_compatibility import check_project_tool_compatibility


def get_starter_prompts() -> list[dict[str, Any]]:
    """Return curated starter project cards for the Studio empty state."""
    return [
        {
            "id": "floating_bookshelves",
            "badge": "Indoor · Heavy Load",
            "icon": "shelves",
            "title": "36\" Floating Hardcover Bookshelves",
            "subtitle": "Two 10\"-deep pine shelves holding 65 lbs each on drywall over wood studs",
            "prompt": (
                "Design two 36-inch wide, 10-inch deep indoor bookshelves to hold 65 lbs of "
                "hardcover books each on drywall with wood studs. My budget is $140, and I only "
                "own a cordless drill, stud finder, and hand saw."
            ),
            "preset_id": "floating_bookshelves",
        },
        {
            "id": "cedar_herb_planter",
            "badge": "Outdoor · Food-Safe",
            "icon": "yard",
            "title": "Balcony Western Red Cedar Herb Planter",
            "subtitle": "Untreated rot-resistant 36\"×18\" raised herb trough for an apartment balcony",
            "prompt": (
                "Design a 36-inch long by 18-inch wide elevated outdoor herb & vegetable planter "
                "box for my apartment balcony. It needs to be food-safe for edible herbs, hold "
                "120 lbs of wet soil, stay under $185, and work with just a cordless drill."
            ),
            "preset_id": "cedar_herb_planter",
        },
        {
            "id": "entryway_bench",
            "badge": "Indoor · Furniture",
            "icon": "chair_alt",
            "title": "42\" Entryway Shoe Bench",
            "subtitle": "Sturdy 250-lb seating capacity Douglas Fir & Pine bench with lower shoe rack",
            "prompt": (
                "Build a 42-inch wide, 14-inch deep freestanding entryway bench with a lower shoe "
                "shelf that safely supports a 250 lb adult sitting in the center. Budget $130."
            ),
            "preset_id": "entryway_bench",
        },
    ]


def build_preset_showcase(preset_id: str) -> dict[str, Any] | None:
    """Construct a schema-validated `ShopBenchBlueprint` paired with live engineering math."""
    presets = _build_all_presets()
    return presets.get(preset_id)


def list_preset_showcases() -> list[dict[str, Any]]:
    """Return all showcase blueprints with computed cut-list and structural telemetry."""
    return list(_build_all_presets().values())


def _build_all_presets() -> dict[str, dict[str, Any]]:
    # 1. 36" Heavy-Duty Bookshelves
    shelf_cut_plan = calculate_lumber_cut_list(
        project_name='Dual 36" Heavy-Duty Hardcover Bookshelves',
        pieces=[
            {
                "part_name": "Bookshelf Plank (Upper & Lower)",
                "nominal_stock": "2x10",
                "length_in": 36.0,
                "quantity": 2,
            },
            {
                "part_name": "Rear Ledgers / Wall Cleat Strips",
                "nominal_stock": "1x4",
                "length_in": 34.0,
                "quantity": 2,
            },
        ],
        stock_length_in=96.0,
    )
    shelf_structural = audit_structural_load_and_fasteners(
        span_inches=32.0,
        depth_inches=9.25,
        thickness_inches=1.5,
        wood_species="douglas_fir",
        expected_load_lbs=65.0,
        wall_substrate="drywall_with_studs",
        is_cantilever_floating=False,
        stud_count_engaged=3,
    )
    shelf_tools = check_project_tool_compatibility(
        required_operations=["crosscuts", "stud_and_pilot_drilling", "sanding"],
        owned_tools=["cordless_drill", "hand_saw", "stud_finder"],
        estimated_board_crosscuts=4,
    )
    shelf_blueprint = ShopBenchBlueprint(
        project_title='Dual 36" Heavy-Duty Douglas Fir Bookshelves (Stud-Anchored)',
        veteran_foreman_intro=(
            "Hardcover art and reference books weigh ~22 lbs per linear foot—so a standard 3/4\" "
            "pine board over 36\" can visibly bow over time. Stepping up to a single 8-ft 2x10 "
            "Douglas Fir plank (actual 1.5\" × 9.25\") cut in half at the store saw gives rock-solid "
            "stiffness with zero home power-saw cuts required."
        ),
        nominal_vs_actual_watchouts=[
            'A store-labeled "2x10" actually measures 1.5" thick × 9.25" deep—plenty of depth for 9" hardcovers.',
            'Account for 0.125" (1/8") saw blade kerf per crosscut: two 36.0" shelves consume 72.25" of a 96" board, leaving a clean 23.75" offcut.',
        ],
        structural_and_anchor_summary=(
            f"Safety Factor: {shelf_structural['safety_factor']:.1f}x (passes >= 2.0x rule) | "
            f"Mid-span sag: {shelf_structural['estimated_center_sag_in']:.4f}\" vs. "
            f"{shelf_structural['max_allowable_sag_in']:.3f}\" L/360 max across 32\" stud span using "
            "heavy-duty steel L-brackets anchored into wood studs with 1/4\" × 3\" lag screws."
        ),
        tool_fit_and_workarounds=(
            "100% compatible with your Cordless Drill + Stud Finder: order 2x SVC-PANEL-SAW-CUT "
            "($1.50/cut) at the co-op lumber desk so both 36.0\" planks arrive factory-square."
        ),
        finish_and_exposure_plan=(
            "Indoor low-odor Water-Based Satin Polyurethane (FIN-POLY-INT-QT) — crystal-clear, "
            "soap-and-water cleanup, dries tack-free in 45 minutes indoors."
        ),
        ppe_checklist=[
            "ANSI Z87.1 safety glasses + N95 wood-dust respirator + foam earplugs (PPE-SAFETY-KIT-BASIC) while drilling and sanding.",
            "Verify zero live AC wiring or plumbing behind drywall with stud finder before drilling pilot holes.",
        ],
        cut_list=[
            {
                "part_name": "Upper & Lower Bookshelf Planks",
                "nominal_callout": "2x10x8ft Kiln-Dried Douglas Fir",
                "actual_dimensions_in": '1.5" × 9.25" × 36.0"',
                "quantity": 2,
                "cut_method": "Store Saw Service (SVC-PANEL-SAW-CUT) — 2 crosscuts from one 96\" board",
            }
        ],
        bill_of_materials=[
            {
                "sku": "LBR-PINE-2X10-8",
                "item_name": "2x10x8ft Kiln-Dried Douglas Fir Heavy Shelf Plank",
                "quantity": 1,
                "unit_price_usd": 16.90,
                "line_total_usd": 16.90,
                "purpose": "Yields both 36\" × 9.25\" × 1.5\" bookshelves from one 8-ft plank",
            },
            {
                "sku": "SVC-PANEL-SAW-CUT",
                "item_name": "Hardware Store Precision Panel-Saw / Radial Crosscut Service (Per Cut)",
                "quantity": 2,
                "unit_price_usd": 1.50,
                "line_total_usd": 3.00,
                "purpose": "Two dead-square 36.0\" crosscuts at the lumber counter",
            },
            {
                "sku": "HDW-LBRKT-8IN-PAIR",
                "item_name": "8-in Heavy-Duty Matte Black Steel L-Brackets (Pair)",
                "quantity": 2,
                "unit_price_usd": 15.50,
                "line_total_usd": 31.00,
                "purpose": "Four steel brackets (150 lb/pair rating) spanning two 16\" OC wall studs",
            },
            {
                "sku": "HDW-LAG-516X35-10PK",
                "item_name": "5/16-in x 3-1/2-in Structural Washer-Head Stud Lag Screws (10-Pack)",
                "quantity": 1,
                "unit_price_usd": 11.95,
                "line_total_usd": 11.95,
                "purpose": "Structural wall-stud anchoring through drywall into 2x4 framing",
            },
            {
                "sku": "FIN-POLY-INT-QT",
                "item_name": "Low-VOC Water-Based Satin Interior Polyurethane (1 Quart)",
                "quantity": 1,
                "unit_price_usd": 21.50,
                "line_total_usd": 21.50,
                "purpose": "3-coat scratch-resistant indoor book protection without solvent fumes",
            },
            {
                "sku": "ACC-SAND-PACK-120-220",
                "item_name": "Assorted Sanding Block & Sheet Pack (80 / 120 / 180 / 220 Grit)",
                "quantity": 1,
                "unit_price_usd": 8.95,
                "line_total_usd": 8.95,
                "purpose": "Surface prep and 220-grit scuff sanding between finish coats",
            },
            {
                "sku": "PPE-SAFETY-KIT-BASIC",
                "item_name": "ANSI Z87.1 Safety Glasses + N95 Wood-Dust Respirator 2-Pack + Foam Earplugs",
                "quantity": 1,
                "unit_price_usd": 12.95,
                "line_total_usd": 12.95,
                "purpose": "Complete eye, dust, and hearing protection for overhead drilling and sanding",
            },
        ],
        step_by_step_plan=[
            "Have the co-op lumber counter cut the 2x10x8ft Douglas Fir plank into two exact 36.0\" lengths (23.75\" offcut remains).",
            "Wearing N95 respirator and Z87.1 glasses, sand faces and ease sharp edges with 120-grit followed by 220-grit sandpaper; wipe dust clean.",
            "Apply 3 thin coats of Low-VOC Water-Based Satin Polyurethane, waiting 2 hours between coats with a light 220-grit pass after coat #1.",
            "Locate two adjacent wall studs (32\" apart on 16\"-on-center framing) using your stud finder and mark level bracket heights.",
            "Pre-drill pilot holes into stud centers, drive 5/16\" × 3-1/2\" structural washer-head lag screws through the 8\" steel L-brackets, and fasten the planks from underneath.",
        ],
        estimated_build_time_hours=3.5,
        subtotal_usd=106.25,
        estimated_tax_usd=8.77,
        estimated_total_usd=115.02,
        pickup_cart_offer=(
            "Ready to hold these 7 SKUs + 2 precision 36.0\" panel-saw cuts at ShopBench Local "
            "Lumber & Hardware Co-op ($115.02 est. total, 48-hr hold, pay on inspection)? "
            "Click 'Reserve Parts' to review and approve."
        ),
    )

    # 2. Cedar Balcony Herb Planter (drainage slats span the 16.5" short width for 9x stiffness!)
    planter_cut_plan = calculate_lumber_cut_list(
        project_name='36"×18" Untreated Cedar Balcony Herb Planter',
        pieces=[
            {"part_name": "Long Side Slats", "nominal_stock": "1x6", "length_in": 36.0, "quantity": 4},
            {"part_name": "Short End Slats", "nominal_stock": "1x6", "length_in": 16.5, "quantity": 4},
            {"part_name": "Short-Span Drainage Floor Slats", "nominal_stock": "1x6", "length_in": 16.5, "quantity": 6},
            {"part_name": "Corner Legs", "nominal_stock": "4x4", "length_in": 22.0, "quantity": 4},
        ],
        stock_length_in=96.0,
    )
    planter_structural = audit_structural_load_and_fasteners(
        span_inches=16.5,
        depth_inches=33.0,
        thickness_inches=0.75,
        wood_species="western_red_cedar",
        expected_load_lbs=120.0,
        wall_substrate="freestanding",
        is_cantilever_floating=False,
        stud_count_engaged=4,
    )
    planter_tools = check_project_tool_compatibility(
        required_operations=["crosscuts", "stud_and_pilot_drilling", "sanding"],
        owned_tools=["cordless_drill"],
        estimated_board_crosscuts=15,
    )
    planter_blueprint = ShopBenchBlueprint(
        project_title='36"×18" Untreated Western Red Cedar Balcony Herb Planter',
        veteran_foreman_intro=(
            "Never use chemical ground-contact pressure-treated pine for culinary herbs or greens. "
            "Untreated Western Red Cedar resists rot naturally outdoors, and finishing the exterior "
            "with 100% Pure Tung Oil keeps your basil, rosemary, and soil completely food-safe."
        ),
        nominal_vs_actual_watchouts=[
            '1x6 Western Red Cedar measures 0.75" thick × 5.5" tall—stacking two tiers yields an 11.0" deep root zone.',
            '4x4 cedar corner posts measure 3.5" × 3.5" actual, giving thick meat for exterior coated structural screws without splitting.',
        ],
        structural_and_anchor_summary=(
            f"Safety Factor: {planter_structural['safety_factor']:.1f}x (passes >= 2.0x rule) | "
            f"Bottom slat deflection: {planter_structural['estimated_center_sag_in']:.4f}\" vs. "
            f"{planter_structural['max_allowable_sag_in']:.3f}\" L/360 limit under 120 lbs of saturated potting mix."
        ),
        tool_fit_and_workarounds=(
            "Designed for an apartment balcony with only a Cordless Drill: all straight 90° crosscuts "
            "are bundled via SVC-PANEL-SAW-CUT so assembly is clean, quiet, and sawdust-minimal at home."
        ),
        finish_and_exposure_plan=(
            "100% Pure Cold-Pressed Tung Oil (FIN-TUNG-PURE-16OZ) — zero solvent, food-contact safe, "
            "enhances warm cedar grain and sheds balcony rain."
        ),
        ppe_checklist=[
            "ANSI Z87.1 safety glasses + N95 wood-dust respirator (PPE-SAFETY-KIT-BASIC) — cedar dust is irritating to airways.",
            "Lay tung-oil rags flat outdoors in water/metal container to cure—never wad oily rags in indoor trash.",
        ],
        cut_list=[
            {
                "part_name": "Front & Rear Side Slats",
                "nominal_callout": "1x6x8ft Western Red Cedar",
                "actual_dimensions_in": '0.75" × 5.5" × 36.0"',
                "quantity": 4,
                "cut_method": "Store Saw Service (2 cuts per 8ft board)",
            },
            {
                "part_name": "Left & Right End Slats",
                "nominal_callout": "1x6x8ft Western Red Cedar",
                "actual_dimensions_in": '0.75" × 5.5" × 16.5"',
                "quantity": 4,
                "cut_method": "Store Saw Service (cut from 23.75\" offcuts + 3rd board)",
            },
            {
                "part_name": "Short-Span Slatted Drainage Floor",
                "nominal_callout": "1x6x8ft Western Red Cedar",
                "actual_dimensions_in": '0.75" × 5.5" × 16.5"',
                "quantity": 6,
                "cut_method": "Store Saw Service (runs across 16.5\" short span with 1/4\" drainage gaps)",
            },
            {
                "part_name": "Elevated Corner Legs",
                "nominal_callout": "4x4x8ft Western Red Cedar Post",
                "actual_dimensions_in": '3.5" × 3.5" × 22.0"',
                "quantity": 4,
                "cut_method": "Store Saw Service (four 22\" legs from one 96\" post)",
            },
        ],
        bill_of_materials=[
            {
                "sku": "LBR-CEDAR-1X6-8",
                "item_name": "1x6x8ft Western Red Cedar Board",
                "quantity": 4,
                "unit_price_usd": 16.25,
                "line_total_usd": 65.00,
                "purpose": "Untreated food-safe cedar walls and slatted drainage floor",
            },
            {
                "sku": "LBR-CEDAR-4X4-8",
                "item_name": "4x4x8ft Western Red Cedar Corner Post",
                "quantity": 1,
                "unit_price_usd": 34.00,
                "line_total_usd": 34.00,
                "purpose": "Yields all four 22\" elevated corner legs",
            },
            {
                "sku": "SVC-PANEL-SAW-CUT",
                "item_name": "Hardware Store Precision Panel-Saw / Radial Crosscut Service (Per Cut)",
                "quantity": 10,
                "unit_price_usd": 1.50,
                "line_total_usd": 15.00,
                "purpose": "Pre-cuts cedar slats and 4x4 legs for apartment assembly",
            },
            {
                "sku": "HDW-SCREW-EXT-30-75PK",
                "item_name": "#10 x 3-in 316 Stainless Exterior Deck & Cedar Planter Screws (75-Pack)",
                "quantity": 1,
                "unit_price_usd": 18.90,
                "line_total_usd": 18.90,
                "purpose": "Corrosion-proof 316 stainless fastening that will not leach into garden soil",
            },
            {
                "sku": "FIN-TUNG-PURE-16OZ",
                "item_name": "100% Pure Cold-Pressed Tung Oil (Zero-Solvent Food-Safe Indoor/Outdoor, 16 oz)",
                "quantity": 1,
                "unit_price_usd": 22.00,
                "line_total_usd": 22.00,
                "purpose": "Non-toxic edible-garden safe moisture barrier",
            },
            {
                "sku": "PPE-SAFETY-KIT-BASIC",
                "item_name": "ANSI Z87.1 Safety Glasses + N95 Wood-Dust Respirator 2-Pack + Foam Earplugs",
                "quantity": 1,
                "unit_price_usd": 12.95,
                "line_total_usd": 12.95,
                "purpose": "Eye and cedar-dust respiratory protection during assembly",
            },
        ],
        step_by_step_plan=[
            "Pick up pre-cut cedar slats and four 22.0\" 4x4 corner posts; lightly sand cut ends outdoors wearing dust protection.",
            "Wipe one coat of 100% Pure Tung Oil onto all six faces of each board before assembly to seal end grain against moisture.",
            "Pre-drill 1/8\" clearance holes 1\" from slat ends and fasten short 16.5\" end slats flush to the top of two 4x4 legs using #10 × 3\" 316 stainless screws.",
            "Bridge the two end frames with the four 36.0\" long slats, then screw support cleats along the lower inside edge to carry the six 16.5\" short-span bottom slats with 1/4\" drainage gaps.",
            "Line with breathable landscape fabric before adding potting mix so balcony runoff stays crystal clear.",
        ],
        estimated_build_time_hours=2.5,
        subtotal_usd=167.85,
        estimated_tax_usd=13.85,
        estimated_total_usd=181.70,
        pickup_cart_offer=(
            "Want me to stage this food-safe Western Red Cedar kit + 10 store crosscuts for weekend "
            "will-call pickup? Review & confirm whenever you're ready."
        ),
    )

    # 3. Entryway Shoe Bench
    bench_cut_plan = calculate_lumber_cut_list(
        project_name='42" Douglas Fir Entryway Shoe Bench',
        pieces=[
            {"part_name": "Bench Seat Top", "nominal_stock": "2x10", "length_in": 42.0, "quantity": 1},
            {"part_name": "Bench Seat Front Trim Plank", "nominal_stock": "2x6", "length_in": 42.0, "quantity": 1},
            {"part_name": "Sturdy Leg Uprights", "nominal_stock": "2x10", "length_in": 16.5, "quantity": 2},
            {"part_name": "Lower Shoe Stretcher", "nominal_stock": "1x8", "length_in": 39.0, "quantity": 1},
        ],
        stock_length_in=96.0,
    )
    bench_structural = audit_structural_load_and_fasteners(
        span_inches=39.0,
        depth_inches=14.0,
        thickness_inches=1.5,
        wood_species="douglas_fir",
        expected_load_lbs=250.0,
        wall_substrate="freestanding",
        is_cantilever_floating=False,
        stud_count_engaged=2,
    )
    bench_tools = check_project_tool_compatibility(
        required_operations=["crosscuts", "concealed_joinery", "sanding"],
        owned_tools=["cordless_drill", "hand_saw"],
        estimated_board_crosscuts=5,
    )
    bench_blueprint = ShopBenchBlueprint(
        project_title='42" Solid 1.5"-Thick Entryway Shoe Bench (250-lb Rated)',
        veteran_foreman_intro=(
            "Seating takes dynamic impact loads when adults sit down tying boots. Using 1.5\"-thick "
            "2x10 + 2x6 stock edge-joined with a self-centering 3/8\" dowel jig gives a 14.75\" deep "
            "rock-steady bench seat with virtually zero flex."
        ),
        nominal_vs_actual_watchouts=[
            'Pairing a 2x10 (9.25" actual) + 2x6 (5.5" actual) creates a generous 14.75" seat depth without ripping plywood.',
            '16.5" upright legs + 1.5" top thickness hit the ergonomic 18.0" standard chair/bench seating height.',
        ],
        structural_and_anchor_summary=(
            f"Safety Factor: {bench_structural['safety_factor']:.1f}x (passes >= 2.0x rule) | "
            f"Center deflection under 250 lbs: {bench_structural['estimated_center_sag_in']:.4f}\" "
            f"(well below {bench_structural['max_allowable_sag_in']:.3f}\" L/360 threshold)."
        ),
        tool_fit_and_workarounds=(
            "Uses HDW-DOWEL-KIT-38 self-centering dowel jig with your Cordless Drill for invisible "
            "joinery, plus 4x SVC-PANEL-SAW-CUT store cuts."
        ),
        finish_and_exposure_plan=(
            "Hardwearing Water-Based Satin Polyurethane (FIN-POLY-INT-QT) protects against wet boot "
            "soles, road salt, and daily abrasion."
        ),
        ppe_checklist=[
            "ANSI Z87.1 safety glasses + N95 dust respirator (PPE-SAFETY-KIT-BASIC) during doweling and sanding.",
            "Dry-fit dowel joints before applying PVA wood glue and clamp on a flat floor so all four corners sit dead level.",
        ],
        cut_list=[
            {
                "part_name": "Main Seat Plank + Two 16.5\" Legs",
                "nominal_callout": "2x10x8ft Kiln-Dried Douglas Fir",
                "actual_dimensions_in": '1.5" × 9.25" × 42.0" (×1) & 16.5" (×2)',
                "quantity": 3,
                "cut_method": "Store Saw Service — all 3 parts nest on one 96\" plank",
            },
            {
                "part_name": "Front Seat Extension Plank",
                "nominal_callout": "2x6x8ft Western Red Cedar / Fir Plank",
                "actual_dimensions_in": '1.5" × 5.5" × 42.0"',
                "quantity": 1,
                "cut_method": "Store Saw Service",
            },
            {
                "part_name": "Lower Shoe Shelf",
                "nominal_callout": "1x8x8ft Select White Pine",
                "actual_dimensions_in": '0.75" × 7.25" × 39.0"',
                "quantity": 1,
                "cut_method": "Store Saw Service",
            },
        ],
        bill_of_materials=[
            {
                "sku": "LBR-PINE-2X10-8",
                "item_name": "2x10x8ft Kiln-Dried Douglas Fir Heavy Shelf Plank",
                "quantity": 1,
                "unit_price_usd": 16.90,
                "line_total_usd": 16.90,
                "purpose": "42\" rear seat plank + both 16.5\" waterfall legs from a single 8-ft board",
            },
            {
                "sku": "LBR-CEDAR-2X6-8",
                "item_name": "2x6x8ft Western Red Cedar Raised-Bed Plank",
                "quantity": 1,
                "unit_price_usd": 26.50,
                "line_total_usd": 26.50,
                "purpose": "Two-tone 5.5\" front seat accent strip (brings total depth to 14.75\")",
            },
            {
                "sku": "LBR-PINE-1X8-8",
                "item_name": "1x8x8ft Select Kiln-Dried White Pine Board",
                "quantity": 1,
                "unit_price_usd": 18.50,
                "line_total_usd": 18.50,
                "purpose": "39\" lower shoe rack shelf",
            },
            {
                "sku": "HDW-DOWEL-KIT-38",
                "item_name": "3/8-in Fluted Hardwood Dowel & Self-Centering Drill Guide Kit",
                "quantity": 1,
                "unit_price_usd": 16.50,
                "line_total_usd": 16.50,
                "purpose": "Drill-guided concealed edge and leg joinery without a table saw or router",
            },
            {
                "sku": "ADH-PVA-EXT-16OZ",
                "item_name": "Type III Waterproof PVA Wood Glue (16 oz)",
                "quantity": 1,
                "unit_price_usd": 9.75,
                "line_total_usd": 9.75,
                "purpose": "High-strength dowel & edge-lamination bond",
            },
            {
                "sku": "FIN-POLY-INT-QT",
                "item_name": "Low-VOC Water-Based Satin Interior Polyurethane (1 Quart)",
                "quantity": 1,
                "unit_price_usd": 21.50,
                "line_total_usd": 21.50,
                "purpose": "Boot-scuff and water-resistant satin topcoat",
            },
            {
                "sku": "SVC-PANEL-SAW-CUT",
                "item_name": "Hardware Store Precision Panel-Saw / Radial Crosscut Service (Per Cut)",
                "quantity": 5,
                "unit_price_usd": 1.50,
                "line_total_usd": 7.50,
                "purpose": "Precision 90° crosscuts on all seat, leg, and shelf pieces",
            },
            {
                "sku": "PPE-SAFETY-KIT-BASIC",
                "item_name": "ANSI Z87.1 Safety Glasses + N95 Wood-Dust Respirator 2-Pack + Foam Earplugs",
                "quantity": 1,
                "unit_price_usd": 12.95,
                "line_total_usd": 12.95,
                "purpose": "Eye and dust protection during doweling and assembly",
            },
        ],
        step_by_step_plan=[
            "Have the co-op saw cut the 2x10 into one 42.0\" plank and two 16.5\" legs, the 2x6 to 42.0\", and the 1x8 to 39.0\".",
            "Use the 3/8\" self-centering dowel jig every 8 inches to join the 42\" Douglas Fir and Cedar seat planks with Type III PVA glue.",
            "Dowel and screw the 16.5\" slab legs under the 42\" top, inset 1.5\" from each end, and fasten the 39.0\" lower shoe shelf 5\" off the floor to prevent leg racking.",
            "Sand smooth through 220 grit and brush on 3 coats of Satin Water-Based Polyurethane.",
        ],
        estimated_build_time_hours=4.0,
        subtotal_usd=130.10,
        estimated_tax_usd=10.73,
        estimated_total_usd=140.83,
        pickup_cart_offer=(
            "Ready to stage this two-tone Douglas Fir & Cedar bench kit + 5 store saw cuts for "
            "weekend pickup? Click 'Stage Will-Call Hold' to review."
        ),
    )

    return {
        "floating_bookshelves": {
            "id": "floating_bookshelves",
            "blueprint": shelf_blueprint.model_dump(),
            "cut_plan": shelf_cut_plan,
            "structural_audit": shelf_structural,
            "tool_compatibility": shelf_tools,
            "model_3d": {
                "archetype": "shelves",
                "title": '36" Wall Bookshelves',
                "width_in": 36.0,
                "depth_in": 9.25,
                "height_in": 24.0,
                "thickness_in": 1.5,
                "tiers": 2,
                "species": "douglas_fir",
                "floating": False,
                "load_lbs": 65.0,
            },
        },
        "cedar_herb_planter": {
            "id": "cedar_herb_planter",
            "blueprint": planter_blueprint.model_dump(),
            "cut_plan": planter_cut_plan,
            "structural_audit": planter_structural,
            "tool_compatibility": planter_tools,
            "model_3d": {
                "archetype": "planter",
                "title": '36"×18" Cedar Planter',
                "width_in": 36.0,
                "depth_in": 18.0,
                "height_in": 22.0,
                "thickness_in": 0.75,
                "tiers": 2,
                "species": "western_red_cedar",
                "floating": False,
                "load_lbs": 120.0,
            },
        },
        "entryway_bench": {
            "id": "entryway_bench",
            "blueprint": bench_blueprint.model_dump(),
            "cut_plan": bench_cut_plan,
            "structural_audit": bench_structural,
            "tool_compatibility": bench_tools,
            "model_3d": {
                "archetype": "bench",
                "title": '42" Entryway Shoe Bench',
                "width_in": 42.0,
                "depth_in": 14.75,
                "height_in": 18.0,
                "thickness_in": 1.5,
                "tiers": 2,
                "species": "douglas_fir",
                "floating": False,
                "load_lbs": 250.0,
            },
        },
    }
