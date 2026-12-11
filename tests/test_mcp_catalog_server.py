"""Tests for the local stdio MCP hardware catalog server & ADK McpToolset integration."""

from __future__ import annotations

import pytest

from shopbench.mcp_server.hardware_catalog_mcp import (
    get_hardware_sku_details,
    search_hardware_and_lumber_catalog,
)
from shopbench.tools.catalog_toolset import build_hardware_catalog_tools


@pytest.mark.asyncio
async def test_catalog_search_filters_outdoor_and_food_safe_cedar() -> None:
    res = await search_hardware_and_lumber_catalog(
        query="cedar",
        indoor_or_outdoor="outdoor",
        food_safe_only=True,
    )
    assert res["status"] == "success"
    assert res["match_count"] >= 3
    skus = {item["sku"] for item in res["items"]}
    assert "LBR-CEDAR-1X6-8" in skus
    assert "LBR-CEDAR-2X6-8" in skus
    # Pressure-treated pine is NOT food_safe and must be excluded
    assert "LBR-PT-4X4-8" not in skus


@pytest.mark.asyncio
async def test_catalog_guided_error_on_impossible_walnut_budget() -> None:
    res = await search_hardware_and_lumber_catalog(
        query="walnut",
        max_unit_price_usd=5.0,
    )
    assert res["status"] == "error"
    assert res["error_code"] == "ZERO_CATALOG_MATCHES_UNDER_BUDGET"
    assert "PLY-BBIRCH-34-2X4" in res["recovery_hint"]
    assert len(res["valid_options"]) >= 3


@pytest.mark.asyncio
async def test_get_hardware_sku_details_found_and_unknown_recovery() -> None:
    found = await get_hardware_sku_details("FIN-TUNG-PURE-16OZ")
    assert found["status"] == "success"
    assert found["item"]["food_safe"] is True
    assert found["item"]["indoor_outdoor_rating"] == "both"

    missing = await get_hardware_sku_details("LBR-UNICORN-999")
    assert missing["status"] == "error"
    assert missing["error_code"] == "UNKNOWN_CATALOG_SKU"
    assert any(opt.startswith("LBR-") for opt in missing["valid_options"])


@pytest.mark.asyncio
async def test_live_stdio_mcp_toolset_spawns_and_executes_query() -> None:
    """End-to-end integration test over real subprocess stdio MCP protocol via ADK McpToolset."""
    tools = build_hardware_catalog_tools(use_mcp=True)
    assert len(tools) == 1
    mcp_toolset = tools[0]
    try:
        discovered_tools = await mcp_toolset.get_tools()
        discovered_names = {t.name for t in discovered_tools}
        assert discovered_names == {
            "search_hardware_and_lumber_catalog",
            "get_hardware_sku_details",
        }
        search_tool = next(
            t for t in discovered_tools if t.name == "search_hardware_and_lumber_catalog"
        )
        mcp_response = await search_tool.run_async(
            args={"query": "1x10 pine", "indoor_or_outdoor": "indoor"},
            tool_context=None,  # type: ignore[arg-type]
        )
        assert "LBR-PINE-1X10-8" in str(mcp_response)
    finally:
        await mcp_toolset.close()
