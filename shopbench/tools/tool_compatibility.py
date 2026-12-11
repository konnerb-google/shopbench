"""Tool inventory compatibility and store-cut / jig workaround advisor (Pillar 1, Criterion 2)."""

from __future__ import annotations

from typing import Any

from google.adk.tools.tool_context import ToolContext

from shopbench.memory.async_memory import KNOWN_TOOL_ALIASES, get_maker_profile_store
from shopbench.observability.tracing import traced_span
from shopbench.schemas import ToolCompatibilityResult, ToolErrorResponse

SUPPORTED_OPERATIONS: tuple[str, ...] = (
    "crosscuts",
    "sheet_ripping",
    "concealed_joinery",
    "pocket_joinery",
    "stud_and_pilot_drilling",
    "edge_routing",
    "sanding",
    "edge_banding",
)


def _normalize_tool_inventory(raw_tools: list[str]) -> list[str]:
    normalized: list[str] = []
    for raw in raw_tools:
        low = raw.strip().lower().replace("-", " ").replace("_", " ")
        matched_key: str | None = None
        for canonical, aliases in KNOWN_TOOL_ALIASES.items():
            if low == canonical.replace("_", " ") or any(alias in low for alias in aliases):
                matched_key = canonical
                break
        final_name = matched_key or low.replace(" ", "_")
        if final_name and final_name not in normalized:
            normalized.append(final_name)
    return normalized


def check_project_tool_compatibility(
    required_operations: list[str],
    owned_tools: list[str] | None = None,
    estimated_board_crosscuts: int = 4,
    estimated_sheet_rips: int = 0,
    tool_context: ToolContext | None = None,
) -> dict[str, Any]:
    """Audit required woodworking operations against the maker's owned tools and prescribe workarounds.

    Purpose:
        Prevents weekend makers from buying plans they cannot execute at home (such as ripping
        4x8 plywood without a table saw or cutting mortises without a router) by mapping every
        missing power tool to a concrete, safe hardware-store cut (`SVC-PANEL-SAW-CUT`) or
        drill-friendly jig (`HDW-DOWEL-KIT-38`).

    When to call:
        - Call during parallel engineering scouting on every DIY project.
        - Pass `owned_tools` explicitly if the user stated them in the prompt, OR omit
          `owned_tools` to automatically load the maker's saved workshop inventory from
          session state / persistent memory.

    When NOT to call:
        - Do NOT call to look up SKU prices (use `search_hardware_and_lumber_catalog`).

    Args:
        required_operations: Non-empty list of operations needed for the project. Supported
            values: `'crosscuts'`, `'sheet_ripping'`, `'concealed_joinery'`, `'pocket_joinery'`,
            `'stud_and_pilot_drilling'`, `'edge_routing'`, `'sanding'`, `'edge_banding'`.
        owned_tools: Optional list of tools the maker owns (e.g., `['cordless drill', 'hand saw']`).
            When omitted or empty, automatically falls back to `user:owned_tools` in session
            state and persistent `MakerProfileStore`.
        estimated_board_crosscuts: Approximate number of board length cuts (`0` to `100`).
        estimated_sheet_rips: Approximate number of long rip cuts in sheet goods or wide boards
            (`0` to `50`).

    Returns:
        `ToolCompatibilityResult` dictionary with `fully_compatible_as_is`,
        `feasible_with_workarounds`, `owned_tools_matched`, `missing_ideal_tools`,
        `prescribed_workarounds`, and `estimated_store_cut_count`; OR a guided
        `ToolErrorResponse` if `required_operations` is empty or unrecognized.
    """
    with traced_span(
        "shopbench.tools.check_tool_compatibility",
        {"shopbench.operations_count": len(required_operations or [])},
    ):
        if not required_operations:
            return ToolErrorResponse(
                error_code="EMPTY_REQUIRED_OPERATIONS",
                message="required_operations cannot be empty.",
                recovery_hint="Specify at least one operation such as 'crosscuts' or 'stud_and_pilot_drilling'.",
                valid_options=list(SUPPORTED_OPERATIONS),
            ).model_dump()

        unknown_ops = [op for op in required_operations if op.strip().lower() not in SUPPORTED_OPERATIONS]
        if unknown_ops:
            return ToolErrorResponse(
                error_code="UNSUPPORTED_WOODWORKING_OPERATION",
                message=f"Unrecognized operation(s): {', '.join(unknown_ops)}.",
                recovery_hint="Map operations to the supported operation vocabulary in `valid_options`.",
                valid_options=list(SUPPORTED_OPERATIONS),
            ).model_dump()

        resolved_raw_tools: list[str] = list(owned_tools or [])
        if tool_context is not None:
            state_tools = list(tool_context.state.get("user:owned_tools") or [])
            if resolved_raw_tools:
                # Persist newly supplied tools into session state as well
                merged_for_state = _normalize_tool_inventory(state_tools + resolved_raw_tools)
                tool_context.state["user:owned_tools"] = merged_for_state
                resolved_raw_tools = merged_for_state
            elif state_tools:
                resolved_raw_tools = state_tools
            else:
                uid = str(getattr(tool_context, "user_id", None) or "default_maker")
                profile = get_maker_profile_store().get_profile_sync(uid)
                resolved_raw_tools = list(profile.get("owned_tools") or [])

        inventory = _normalize_tool_inventory(resolved_raw_tools)
        missing_ideal: list[str] = []
        workarounds: list[str] = []
        store_cuts = 0

        ops_set = {op.strip().lower() for op in required_operations}

        if "sheet_ripping" in ops_set:
            if "table_saw" not in inventory and "circular_saw" not in inventory:
                missing_ideal.append("table_saw (or circular_saw + straightedge guide)")
                rips = max(2, estimated_sheet_rips)
                store_cuts += rips
                workarounds.append(
                    f"Order {rips}x `SVC-PANEL-SAW-CUT` ($1.50/cut) at the hardware store's "
                    "vertical panel saw—never attempt long rip cuts by hand without a track/table saw—or "
                    "buy pre-sized 1x10 / 24\"x48\" project panels (`PLY-BBIRCH-34-2X4`)."
                )

        if "crosscuts" in ops_set:
            if not any(t in inventory for t in ("miter_saw", "circular_saw", "table_saw")):
                missing_ideal.append("miter_saw")
                if "hand_saw" in inventory:
                    if estimated_board_crosscuts > 4:
                        assisted_cuts = estimated_board_crosscuts - 2
                        store_cuts += assisted_cuts
                        workarounds.append(
                            f"Have the lumber desk make the {assisted_cuts} primary 90-degree length cuts "
                            "via `SVC-PANEL-SAW-CUT` ($1.50/cut) for factory-square ends, and use your "
                            "`hand_saw` clamped against a speed-square scrap guide for final trim cuts."
                        )
                    else:
                        workarounds.append(
                            "Clamp a scrap 1x4 straightedge square across the board as a saw guide so "
                            "your `hand_saw` tracks dead-plumb 90-degree crosscuts; optionally add "
                            f"{max(2, estimated_board_crosscuts)}x `SVC-PANEL-SAW-CUT` ($1.50/cut) for instant store cuts."
                        )
                        store_cuts += max(2, estimated_board_crosscuts)
                else:
                    cuts_needed = max(2, estimated_board_crosscuts)
                    store_cuts += cuts_needed
                    workarounds.append(
                        f"No saw in workshop inventory—add {cuts_needed}x `SVC-PANEL-SAW-CUT` "
                        "($1.50/cut) so all boards arrive pre-cut to exact finished length."
                    )

        if "concealed_joinery" in ops_set or "pocket_joinery" in ops_set:
            if "pocket_hole_jig" not in inventory and "router" not in inventory:
                missing_ideal.append("pocket_hole_jig")
                workarounds.append(
                    "Use an internal 2x2 or 2x4 stud-mounted wall cleat with countersunk `#8 x 2-1/2\"` "
                    "screws (`HDW-SCREW-INT-25-100PK`), OR add the `HDW-DOWEL-KIT-38` self-centering "
                    "dowel guide ($16.50) which works with any standard `cordless_drill`."
                )

        if "stud_and_pilot_drilling" in ops_set:
            if "cordless_drill" not in inventory and "impact_driver" not in inventory:
                missing_ideal.append("cordless_drill")
                workarounds.append(
                    "A cordless drill/driver is essential for pre-drilling 3/16\" stud pilot holes "
                    "and driving lag screws—rent or borrow a 12V/18V cordless drill from the co-op tool library."
                )

        if "edge_routing" in ops_set and "router" not in inventory:
            missing_ideal.append("router")
            workarounds.append(
                "Skip power routing—ease sharp 90-degree board edges cleanly with 3–4 passes of "
                "120-grit and 180-grit sandpaper on a hand block (`ACC-SAND-PACK-120-220`)."
            )

        if "sanding" in ops_set and "orbital_sander" not in inventory:
            missing_ideal.append("orbital_sander")
            workarounds.append(
                "Use `ACC-SAND-PACK-120-220` hand sanding block progressing 120 -> 180 -> 220 grit "
                "with the wood grain (quiet, low-dust, and apartment-friendly)."
            )

        if "edge_banding" in ops_set:
            workarounds.append(
                "Apply `ACC-EDGEBAND-BIRCH-25FT` pre-glued veneer with a household clothes iron on "
                "medium-high cotton setting, press flat with a scrap block, and flush-trim with a utility blade."
            )

        feasible = not (
            "stud_and_pilot_drilling" in ops_set
            and "cordless_drill" not in inventory
            and "impact_driver" not in inventory
        )
        return ToolCompatibilityResult(
            fully_compatible_as_is=len(missing_ideal) == 0,
            feasible_with_workarounds=feasible,
            owned_tools_matched=inventory,
            missing_ideal_tools=missing_ideal,
            prescribed_workarounds=workarounds or ["Owned shop tools cover every required cut and joint directly."],
            estimated_store_cut_count=store_cuts,
        ).model_dump()
