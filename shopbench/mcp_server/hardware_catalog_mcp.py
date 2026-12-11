"""Local stdio MCP Server exposing ShopBench's hardware & lumber catalog (Pillar 1, Criterion 2).

Backed by `shopbench/data/hardware_catalog.json` (35+ curated dimensional lumber boards,
Baltic birch plywood sheets, domestic hardwoods, wall anchors, exterior/food-safe finishes,
PPE, and hardware-store panel-saw cutting services).

Compatible with both MCP Python SDK v2 (`MCPServer`) and v1 (`FastMCP`), and also callable
directly in-process when `USE_MCP_CATALOG=false`.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from shopbench.config.settings import DEFAULT_CATALOG_PATH, get_settings
from shopbench.observability.logging import get_logger, log_structured_event
from shopbench.observability.tracing import traced_span
from shopbench.schemas import HardwareCatalogQuery, ToolErrorResponse

try:
    from mcp.server.mcpserver import MCPServer as _MCPServerClass
except ImportError:  # pragma: no cover - MCP SDK v1 fallback
    from mcp.server.fastmcp import FastMCP as _MCPServerClass  # type: ignore[no-redef]

logger = get_logger("shopbench.mcp_server.hardware_catalog")

VALID_CATEGORIES: tuple[str, ...] = (
    "dimensional_lumber",
    "sheet_goods",
    "hardwood",
    "fasteners_and_anchors",
    "adhesives_and_finishes",
    "accessories",
    "ppe_and_safety",
    "store_services",
)

mcp_server = _MCPServerClass(name="shopbench-hardware-catalog")


def _load_catalog_payload() -> dict[str, Any]:
    """Load the curated JSON catalog from disk."""
    configured = Path(get_settings().catalog_data_path)
    target = configured if configured.exists() else DEFAULT_CATALOG_PATH
    return json.loads(target.read_text(encoding="utf-8"))


@mcp_server.tool()
async def search_hardware_and_lumber_catalog(
    query: str = "",
    category: str | None = None,
    indoor_or_outdoor: str | None = None,
    max_unit_price_usd: float | None = None,
    food_safe_only: bool = False,
) -> dict[str, Any]:
    """Search the ShopBench lumber, fastener, anchor, finish, and store-service catalog.

    Purpose:
        Grounds all material selections, actual dressed dimensions, indoor/outdoor ratings,
        and unit prices in verified catalog inventory so agents never hallucinate SKUs or costs.

    When to call:
        - Call during project scouting whenever you need lumber boards, plywood sheets,
          wall anchors/lag screws, wood glue, interior/exterior/food-safe finishes, PPE,
          or hardware-store panel-saw cutting fees (`SVC-PANEL-SAW-CUT`).
        - Call again with broader filters or alternative species (e.g., `'pine'` or `'birch'`)
          if a premium species exceeds the maker's budget.

    When NOT to call:
        - Do NOT call to compute board bin-packing or kerf math (use `calculate_lumber_cut_list`).
        - Do NOT call when you already have an exact SKU and only need its full spec sheet
          (use `get_hardware_sku_details` instead).

    Args:
        query: Case-insensitive keyword matching SKU, item name, species/material, nominal size,
            or usage notes (e.g., `'cedar'`, `'1x10'`, `'floating'`, `'tung oil'`, `'walnut'`).
            Pass `""` to browse all items matching the other filters.
        category: Optional exact category filter. Valid values: `'dimensional_lumber'`,
            `'sheet_goods'`, `'hardwood'`, `'fasteners_and_anchors'`, `'adhesives_and_finishes'`,
            `'accessories'`, `'ppe_and_safety'`, `'store_services'`.
        indoor_or_outdoor: Optional exposure requirement (`'indoor'`, `'outdoor'`, or `'both'`).
            Passing `'outdoor'` returns items rated `'outdoor'` or `'both'` and excludes indoor-only stock.
        max_unit_price_usd: Optional positive USD ceiling per unit (`0.01` to `5000.0`).
        food_safe_only: Set `True` for raised edible herb/vegetable beds, cutting boards,
            children's toys, or kitchen food-contact surfaces.

    Returns:
        Dictionary containing:
            - `status`: `'success'` or `'error'`
            - `store_name`: Store name fulfilling pickup orders
            - `sales_tax_rate`: Decimal sales tax rate (e.g., `0.0825`)
            - `match_count`: Number of matching catalog items
            - `items`: List of catalog item dicts (`sku`, `name`, `nominal_size`,
              `actual_thickness_in`, `actual_width_in`, `length_in`, `unit_price_usd`,
              `indoor_outdoor_rating`, `food_safe`, `notes`)
        On zero matches or invalid filters, returns a guided `ToolErrorResponse` dictionary
        with `error_code`, `message`, `recovery_hint`, and `valid_options` (including practical
        lower-cost alternatives when budget is too tight).
    """
    with traced_span(
        "shopbench.mcp.search_catalog",
        {
            "shopbench.catalog.query": query,
            "shopbench.catalog.category": category or "any",
            "shopbench.catalog.exposure": indoor_or_outdoor or "any",
            "shopbench.catalog.food_safe_only": food_safe_only,
        },
    ):
        if category and category not in VALID_CATEGORIES:
            return ToolErrorResponse(
                error_code="INVALID_CATALOG_CATEGORY",
                message=f"Unsupported catalog category '{category}'.",
                recovery_hint="Retry `search_hardware_and_lumber_catalog` using one of `valid_options` or omit `category`.",
                valid_options=list(VALID_CATEGORIES),
            ).model_dump()

        if indoor_or_outdoor and indoor_or_outdoor not in {"indoor", "outdoor", "both"}:
            return ToolErrorResponse(
                error_code="INVALID_EXPOSURE_FILTER",
                message=f"Unsupported indoor_or_outdoor value '{indoor_or_outdoor}'.",
                recovery_hint="Pass 'indoor', 'outdoor', or 'both'.",
                valid_options=["indoor", "outdoor", "both"],
            ).model_dump()

        if max_unit_price_usd is not None and max_unit_price_usd <= 0:
            return ToolErrorResponse(
                error_code="NON_POSITIVE_PRICE_FILTER",
                message=f"max_unit_price_usd ({max_unit_price_usd}) must be greater than $0.00.",
                recovery_hint="Provide a realistic positive unit price ceiling in USD or omit `max_unit_price_usd`.",
                valid_options=["15.0", "30.0", "75.0", "100.0"],
            ).model_dump()

        try:
            validated = HardwareCatalogQuery(
                query=query,
                category=category,
                indoor_or_outdoor=indoor_or_outdoor,  # type: ignore[arg-type]
                max_unit_price_usd=max_unit_price_usd,
                food_safe_only=food_safe_only,
            )
        except ValidationError as exc:
            return ToolErrorResponse(
                error_code="CATALOG_QUERY_VALIDATION_ERROR",
                message=f"Invalid catalog search parameters: {exc.errors()[0]['msg']}",
                recovery_hint="Shorten query string and keep max_unit_price_usd between 0.01 and 5000.",
                valid_options=list(VALID_CATEGORIES),
            ).model_dump()

        catalog_data = _load_catalog_payload()
        all_items: list[dict[str, Any]] = catalog_data.get("items", [])

        tokens = [tok for tok in validated.query.lower().replace("-", " ").split() if tok]
        matches_ignoring_price: list[dict[str, Any]] = []
        final_matches: list[dict[str, Any]] = []

        for item in all_items:
            if not item.get("in_stock", True):
                continue
            if validated.category and item.get("category") != validated.category:
                continue
            if validated.indoor_or_outdoor:
                rating = item.get("indoor_outdoor_rating", "both")
                if validated.indoor_or_outdoor == "outdoor" and rating not in {"outdoor", "both"}:
                    continue
                if validated.indoor_or_outdoor == "indoor" and rating not in {"indoor", "both"}:
                    continue
            if validated.food_safe_only and not item.get("food_safe", False):
                continue

            searchable_blob = " ".join(
                [
                    str(item.get("sku", "")),
                    str(item.get("name", "")),
                    str(item.get("category", "")),
                    str(item.get("species_or_material", "")),
                    str(item.get("nominal_size", "")),
                    str(item.get("notes", "")),
                ]
            ).lower().replace("-", " ")

            if tokens and not all(tok in searchable_blob for tok in tokens):
                continue

            matches_ignoring_price.append(item)
            if (
                validated.max_unit_price_usd is None
                or float(item["unit_price_usd"]) <= validated.max_unit_price_usd
            ):
                final_matches.append(item)

        if not final_matches:
            budget_alternatives = [
                f"{alt['sku']}: {alt['name']} (${alt['unit_price_usd']:.2f})"
                for alt in sorted(all_items, key=lambda x: float(x["unit_price_usd"]))
                if alt.get("category") in {"dimensional_lumber", "sheet_goods"}
            ][:5]

            if matches_ignoring_price and validated.max_unit_price_usd is not None:
                cheapest = min(float(m["unit_price_usd"]) for m in matches_ignoring_price)
                return ToolErrorResponse(
                    error_code="ZERO_CATALOG_MATCHES_UNDER_BUDGET",
                    message=(
                        f"No '{validated.query or 'requested'}' items matched under "
                        f"${validated.max_unit_price_usd:.2f}/unit (lowest matching unit price is "
                        f"${cheapest:.2f})."
                    ),
                    recovery_hint=(
                        "Substitute Baltic birch project plywood (`PLY-BBIRCH-34-2X4` at $24.50) "
                        "with iron-on birch edge banding (`ACC-EDGEBAND-BIRCH-25FT`), select kiln-dried "
                        "white pine (`LBR-PINE-1X10-8` at $23.75), or Western Red Cedar (`LBR-CEDAR-1X6-8` "
                        "at $16.25), or ask the maker to adjust the budget."
                    ),
                    valid_options=budget_alternatives,
                ).model_dump()

            return ToolErrorResponse(
                error_code="ZERO_CATALOG_MATCHES",
                message=f"No catalog items matched query='{validated.query}' with the current filters.",
                recovery_hint=(
                    "Broaden `query` (e.g., 'pine', 'cedar', 'birch', 'walnut', 'bracket', "
                    "'screw', 'finish') or relax `category` / `food_safe_only` filters."
                ),
                valid_options=budget_alternatives,
            ).model_dump()

        log_structured_event(
            logger,
            "mcp_catalog_search_completed",
            tool_name="search_hardware_and_lumber_catalog",
            payload={"query": validated.query, "match_count": len(final_matches)},
        )
        return {
            "status": "success",
            "store_name": catalog_data.get("store_name", "ShopBench Hardware Co-op"),
            "sales_tax_rate": catalog_data.get("sales_tax_rate", 0.0825),
            "match_count": len(final_matches),
            "items": final_matches,
        }


@mcp_server.tool()
async def get_hardware_sku_details(sku: str) -> dict[str, Any]:
    """Retrieve full specifications, actual dimensions, and pricing for an exact catalog SKU.

    Purpose:
        Verifies exact dressed thickness/width, indoor/outdoor durability rating, food-safety
        certification, and current unit price for a specific SKU before finalizing a BOM or
        pickup cart reservation.

    When to call:
        - Call when confirming exact dimensions or pricing for a known SKU (such as
          `'LBR-PINE-1X10-8'`, `'HDW-LAG-516X35-10PK'`, `'FIN-TUNG-PURE-16OZ'`, or
          `'SVC-PANEL-SAW-CUT'`).

    When NOT to call:
        - Do NOT call with vague keywords like `'wood'` or `'screws'`; call
          `search_hardware_and_lumber_catalog` first to discover valid SKUs.

    Args:
        sku: Exact case-insensitive catalog SKU string (e.g., `'PLY-BBIRCH-34-4X8'`).

    Returns:
        Dictionary with `status='success'` and `item` containing full SKU metadata, or a
        guided `ToolErrorResponse` listing valid nearby SKUs if the identifier is unknown.
    """
    clean_sku = (sku or "").strip().upper()
    with traced_span("shopbench.mcp.get_sku", {"shopbench.catalog.sku": clean_sku}):
        if not clean_sku:
            return ToolErrorResponse(
                error_code="EMPTY_SKU",
                message="SKU parameter cannot be empty.",
                recovery_hint="Call `search_hardware_and_lumber_catalog` first to find valid SKUs.",
                valid_options=["LBR-PINE-1X10-8", "LBR-CEDAR-2X6-8", "PLY-BBIRCH-34-2X4"],
            ).model_dump()

        catalog_data = _load_catalog_payload()
        all_items: list[dict[str, Any]] = catalog_data.get("items", [])
        for item in all_items:
            if str(item.get("sku", "")).upper() == clean_sku:
                return {
                    "status": "success",
                    "store_name": catalog_data.get("store_name", "ShopBench Hardware Co-op"),
                    "sales_tax_rate": catalog_data.get("sales_tax_rate", 0.0825),
                    "item": item,
                }

        prefix = clean_sku.split("-", maxsplit=1)[0]
        suggestions = [
            str(it["sku"]) for it in all_items if str(it["sku"]).startswith(prefix)
        ][:8] or [str(it["sku"]) for it in all_items[:8]]
        return ToolErrorResponse(
            error_code="UNKNOWN_CATALOG_SKU",
            message=f"SKU '{clean_sku}' does not exist in the ShopBench hardware catalog.",
            recovery_hint=(
                "Use `search_hardware_and_lumber_catalog` to look up grounded SKUs rather than "
                "guessing identifiers."
            ),
            valid_options=suggestions,
        ).model_dump()


def main() -> None:
    """Entrypoint for running the ShopBench hardware catalog MCP server over stdio."""
    mcp_server.run(transport="stdio")


if __name__ == "__main__":
    main()
