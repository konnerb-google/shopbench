"""Lumber cut-list optimization and nominal-vs-actual dimension math (Pillar 1, Criterion 2)."""

from __future__ import annotations

from typing import Any

from pydantic import ValidationError

from shopbench.observability.tracing import traced_span
from shopbench.schemas import (
    CutListInput,
    CutListPlan,
    RequestedPieceSpec,
    StockBoardAllocation,
    ToolErrorResponse,
)

# Standard North American S4S dressed lumber and cabinet plywood actual dimensions (inches):
# (actual_thickness_in, actual_width_in, nominal_thickness_for_bdft, nominal_width_for_bdft)
NOMINAL_TO_ACTUAL_IN: dict[str, tuple[float, float, float, float]] = {
    "1x2": (0.75, 1.5, 1.0, 2.0),
    "1x3": (0.75, 2.5, 1.0, 3.0),
    "1x4": (0.75, 3.5, 1.0, 4.0),
    "1x6": (0.75, 5.5, 1.0, 6.0),
    "1x8": (0.75, 7.25, 1.0, 8.0),
    "1x10": (0.75, 9.25, 1.0, 10.0),
    "1x12": (0.75, 11.25, 1.0, 12.0),
    "2x2": (1.5, 1.5, 2.0, 2.0),
    "2x4": (1.5, 3.5, 2.0, 4.0),
    "2x6": (1.5, 5.5, 2.0, 6.0),
    "2x8": (1.5, 7.25, 2.0, 8.0),
    "2x10": (1.5, 9.25, 2.0, 10.0),
    "2x12": (1.5, 11.25, 2.0, 12.0),
    "4x4": (3.5, 3.5, 4.0, 4.0),
    "4/4_walnut_1x10": (0.8125, 9.25, 1.0, 10.0),
    "8/4_walnut_2x10": (1.75, 9.5, 2.0, 10.0),
    "3/4_plywood": (0.71, 48.0, 0.75, 48.0),
    "3/4_half_plywood": (0.71, 24.0, 0.75, 24.0),
    "1/4_plywood": (0.25, 24.0, 0.25, 24.0),
}


def _normalize_nominal_key(raw: str) -> str:
    cleaned = raw.strip().lower().replace(" ", "_").replace("-", "_")
    aliases = {
        "3/4x48x96": "3/4_plywood",
        "3/4_birch_plywood": "3/4_plywood",
        "plywood_3/4": "3/4_plywood",
        "3/4x24x48": "3/4_half_plywood",
        "1/4x24x48": "1/4_plywood",
    }
    return aliases.get(cleaned, cleaned)


def calculate_lumber_cut_list(
    project_name: str,
    pieces: list[dict[str, Any]],
    stock_length_in: float = 96.0,
    saw_kerf_in: float = 0.125,
) -> dict[str, Any]:
    """Generate a waste-minimized lumber/sheet cut list accounting for actual sizes and blade kerf.

    Purpose:
        Converts finished DIY component dimensions into an exact shopping count and per-board
        cutting layout using First-Fit-Decreasing (FFD) bin packing while translating nominal
        store labels (e.g., `2x4`, `1x10`) into true dressed dimensions (`1.5" x 3.5"`,
        `0.75" x 9.25"`) and deducting `0.125"` saw kerf per cut.

    When to call:
        - Call on every DIY build project once desired finished dimensions and lumber callouts
          are identified so board counts, linear/board footage, and offcut waste are exact.
        - Re-call during refinement if board lengths, shelf counts, or stock sizes change.

    When NOT to call:
        - Do NOT call for non-wood hardware items (screws, toggle bolts, glue, finishes).
        - Do NOT pass dimensions in feet or meters without converting to inches first.

    Args:
        project_name: Descriptive project label (2 to 120 characters, e.g., `'36-in Floating Bookshelves'`).
        pieces: Non-empty list of piece dictionaries, each containing:
            - `part_name` (`str`): Label such as `'Upper Bookshelf Plank'` or `'Rear Stud Cleat'`.
            - `nominal_stock` (`str`): Store callout from `'1x4'`, `'1x6'`, `'1x8'`, `'1x10'`,
              `'1x12'`, `'2x2'`, `'2x4'`, `'2x6'`, `'2x8'`, `'2x10'`, `'2x12'`, `'4x4'`,
              `'3/4_plywood'`, `'3/4_half_plywood'`, `'1/4_plywood'`, `'4/4_walnut_1x10'`,
              or `'8/4_walnut_2x10'`.
            - `length_in` (`float`): Finished piece length in inches (`0.5` to `192.0`).
            - `quantity` (`int`): Number of identical pieces (`1` to `100`).
            - `width_in` (`float`, optional): Finished strip width in inches when ripping plywood.
        stock_length_in: Purchased board or panel length in inches (`24.0` to `192.0`; defaults to
            `96.0` for standard 8-foot lumber, or pass `72.0` for 6-foot hardwood / `48.0` for half-sheets).
        saw_kerf_in: Blade kerf width lost per cut in inches (`0.04` to `0.25`, default `0.125`).

    Returns:
        `CutListPlan` dictionary with `status='success'`, `nominal_to_actual_notes`,
        `boards_to_buy_by_stock`, `board_allocations`, `total_cuts_count`, `total_linear_feet`,
        `total_board_feet`, and `waste_percentage`; OR a guided `ToolErrorResponse` dictionary
        when dimensions are negative, exceed stock length (e.g., `500 ft` span), or use an
        unrecognized nominal size.
    """
    with traced_span(
        "shopbench.tools.calculate_lumber_cut_list",
        {
            "shopbench.project_name": project_name,
            "shopbench.piece_groups": len(pieces) if isinstance(pieces, list) else 0,
            "shopbench.stock_length_in": stock_length_in,
        },
    ):
        if not pieces:
            return ToolErrorResponse(
                error_code="EMPTY_CUT_LIST",
                message="At least one wood component is required to compute a cut list.",
                recovery_hint="Pass a non-empty `pieces` list with `part_name`, `nominal_stock`, `length_in`, and `quantity`.",
                valid_options=sorted(NOMINAL_TO_ACTUAL_IN.keys()),
            ).model_dump()

        # Pre-check implausible / negative / oversized lengths for actionable domain hints
        for raw_piece in pieces:
            if not isinstance(raw_piece, dict):
                continue
            raw_len = raw_piece.get("length_in")
            raw_wid = raw_piece.get("width_in")
            raw_qty = raw_piece.get("quantity", 1)
            part_label = str(raw_piece.get("part_name", "part"))

            if isinstance(raw_len, (int, float)) and raw_len <= 0:
                return ToolErrorResponse(
                    error_code="IMPLAUSIBLE_NEGATIVE_OR_ZERO_DIMENSION",
                    message=(
                        f"Piece '{part_label}' has non-positive length_in={raw_len}. "
                        "Lumber dimensions must be positive inches."
                    ),
                    recovery_hint="Confirm positive finished dimensions in inches with the maker (e.g., 24 to 96 in).",
                    valid_options=["length_in between 1.0 and 96.0 inches"],
                ).model_dump()

            if raw_wid is not None and isinstance(raw_wid, (int, float)) and raw_wid <= 0:
                return ToolErrorResponse(
                    error_code="IMPLAUSIBLE_NEGATIVE_OR_ZERO_DIMENSION",
                    message=(
                        f"Piece '{part_label}' has non-positive width_in={raw_wid}. "
                        "Board widths must be positive inches."
                    ),
                    recovery_hint="Specify a positive width in inches (e.g., 7.25 in for 1x8 or 9.25 in for 1x10).",
                    valid_options=["width_in between 1.5 and 48.0 inches"],
                ).model_dump()

            if isinstance(raw_qty, (int, float)) and raw_qty <= 0:
                return ToolErrorResponse(
                    error_code="INVALID_PIECE_QUANTITY",
                    message=f"Piece '{part_label}' has invalid quantity={raw_qty}.",
                    recovery_hint="Pass an integer quantity >= 1 for every part.",
                    valid_options=["1", "2", "4"],
                ).model_dump()

            if isinstance(raw_len, (int, float)) and raw_len > stock_length_in:
                return ToolErrorResponse(
                    error_code="PIECE_EXCEEDS_STOCK_LENGTH",
                    message=(
                        f"Requested part '{part_label}' ({raw_len}\" = {raw_len / 12.0:.1f} ft) "
                        f"exceeds available stock board length ({stock_length_in}\" = "
                        f"{stock_length_in / 12.0:.1f} ft)."
                    ),
                    recovery_hint=(
                        "Verify whether the maker meant inches instead of feet/cm, split a long "
                        "run into modular 36\"–48\" sections joined over wall studs, or select "
                        "96\"–144\" stock if realistic."
                    ),
                    valid_options=[
                        "24.0 in (2 ft)",
                        "36.0 in (3 ft)",
                        "48.0 in (4 ft)",
                        "72.0 in (6 ft)",
                        "96.0 in (8 ft standard stock)",
                    ],
                ).model_dump()

            nom_key = _normalize_nominal_key(str(raw_piece.get("nominal_stock", "")))
            if nom_key not in NOMINAL_TO_ACTUAL_IN:
                return ToolErrorResponse(
                    error_code="UNKNOWN_NOMINAL_LUMBER_SIZE",
                    message=f"Unrecognized nominal_stock '{raw_piece.get('nominal_stock')}' on '{part_label}'.",
                    recovery_hint="Choose one of the standard dressed lumber or plywood stock sizes in `valid_options`.",
                    valid_options=sorted(NOMINAL_TO_ACTUAL_IN.keys()),
                ).model_dump()

        try:
            normalized_specs = [
                RequestedPieceSpec(
                    part_name=str(p["part_name"]),
                    nominal_stock=_normalize_nominal_key(str(p["nominal_stock"])),
                    length_in=float(p["length_in"]),
                    width_in=float(p["width_in"]) if p.get("width_in") is not None else None,
                    quantity=int(p["quantity"]),
                )
                for p in pieces
            ]
            validated = CutListInput(
                project_name=project_name,
                pieces=normalized_specs,
                stock_length_in=stock_length_in,
                saw_kerf_in=saw_kerf_in,
            )
        except (ValidationError, KeyError, TypeError, ValueError) as exc:
            return ToolErrorResponse(
                error_code="CUT_LIST_VALIDATION_ERROR",
                message=f"Invalid cut-list input: {exc}",
                recovery_hint="Ensure every piece includes `part_name`, valid `nominal_stock`, `length_in` (0.5–192), and `quantity` (1–100).",
                valid_options=sorted(NOMINAL_TO_ACTUAL_IN.keys()),
            ).model_dump()

        # Group expanded individual cuts by nominal_stock for First-Fit-Decreasing (FFD) packing
        grouped_cuts: dict[str, list[tuple[float, str]]] = {}
        for spec in validated.pieces:
            # If ripping strips from plywood, compute how many full-length strips are needed
            actual_t, actual_w, _, _ = NOMINAL_TO_ACTUAL_IN[spec.nominal_stock]
            if "plywood" in spec.nominal_stock and spec.width_in is not None:
                if spec.width_in > actual_w:
                    return ToolErrorResponse(
                        error_code="RIP_WIDTH_EXCEEDS_PANEL_WIDTH",
                        message=(
                            f"Part '{spec.part_name}' width ({spec.width_in}\") exceeds "
                            f"{spec.nominal_stock} width ({actual_w}\")."
                        ),
                        recovery_hint="Use full 48\" wide `3/4_plywood` or narrow the shelf depth.",
                        valid_options=["3/4_plywood (48\" wide)", "3/4_half_plywood (24\" wide)"],
                    ).model_dump()
                strips_per_panel_width = max(
                    1, int((actual_w + validated.saw_kerf_in) // (spec.width_in + validated.saw_kerf_in))
                )
                effective_qty = (spec.quantity + strips_per_panel_width - 1) // strips_per_panel_width
                label = f"{spec.part_name} ({spec.width_in:.2f}\" rip strip, yields {strips_per_panel_width}x)"
                for _ in range(effective_qty):
                    grouped_cuts.setdefault(spec.nominal_stock, []).append((spec.length_in, label))
            else:
                for idx in range(1, spec.quantity + 1):
                    label = f"{spec.part_name} #{idx}" if spec.quantity > 1 else spec.part_name
                    grouped_cuts.setdefault(spec.nominal_stock, []).append((spec.length_in, label))

        allocations: list[StockBoardAllocation] = []
        boards_to_buy: dict[str, int] = {}
        nominal_notes: list[str] = []
        total_cuts = 0
        total_purchased_in = 0.0
        total_net_part_in = 0.0
        total_board_feet = 0.0
        global_board_idx = 0

        for stock_key, cut_items in grouped_cuts.items():
            actual_t, actual_w, nom_t, nom_w = NOMINAL_TO_ACTUAL_IN[stock_key]
            nominal_notes.append(
                f"Nominal '{stock_key}' measures {actual_t}\" thick x {actual_w}\" wide actual S4S."
            )

            # Sort descending by length for optimal FFD packing
            sorted_cuts = sorted(cut_items, key=lambda item: item[0], reverse=True)
            bins: list[dict[str, Any]] = []

            for cut_len, cut_label in sorted_cuts:
                total_net_part_in += cut_len
                placed = False
                for board in bins:
                    # Need kerf if cutting from remaining stock (unless exact flush fit within 1/32")
                    needed = cut_len if abs(board["remaining"] - cut_len) < 0.03 else cut_len + validated.saw_kerf_in
                    if board["remaining"] + 1e-6 >= needed:
                        consumed = min(board["remaining"], cut_len + validated.saw_kerf_in)
                        board["cuts"].append(f"{cut_label}: {cut_len:.2f}\"")
                        board["used"] += consumed
                        board["remaining"] = max(0.0, board["remaining"] - consumed)
                        if board["remaining"] > 0.03 or len(board["cuts"]) > 1:
                            total_cuts += 1
                        placed = True
                        break

                if not placed:
                    exact_full_board = abs(validated.stock_length_in - cut_len) < 0.03
                    consumed = cut_len if exact_full_board else min(validated.stock_length_in, cut_len + validated.saw_kerf_in)
                    if not exact_full_board:
                        total_cuts += 1
                    bins.append(
                        {
                            "cuts": [f"{cut_label}: {cut_len:.2f}\""],
                            "used": consumed,
                            "remaining": max(0.0, validated.stock_length_in - consumed),
                        }
                    )

            boards_to_buy[stock_key] = len(bins)
            for b in bins:
                global_board_idx += 1
                total_purchased_in += validated.stock_length_in
                total_board_feet += (nom_t * nom_w * validated.stock_length_in) / 144.0
                allocations.append(
                    StockBoardAllocation(
                        board_index=global_board_idx,
                        nominal_stock=stock_key,
                        actual_cross_section_in=f'{actual_t}" x {actual_w}"',
                        stock_length_in=round(validated.stock_length_in, 2),
                        assigned_cuts=b["cuts"],
                        used_length_with_kerf_in=round(b["used"], 3),
                        offcut_remaining_in=round(b["remaining"], 3),
                    )
                )

        waste_pct = (
            max(0.0, ((total_purchased_in - total_net_part_in) / total_purchased_in) * 100.0)
            if total_purchased_in > 0
            else 0.0
        )

        return CutListPlan(
            project_name=validated.project_name,
            saw_kerf_in=validated.saw_kerf_in,
            nominal_to_actual_notes=nominal_notes,
            boards_to_buy_by_stock=boards_to_buy,
            board_allocations=allocations,
            total_cuts_count=total_cuts,
            total_linear_feet=round(total_purchased_in / 12.0, 2),
            total_board_feet=round(total_board_feet, 2),
            waste_percentage=round(waste_pct, 2),
        ).model_dump()
