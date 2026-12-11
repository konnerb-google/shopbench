"""ADK McpToolset wiring for the local stdio hardware catalog server with clean fallback."""

from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Any

from google.adk.tools import FunctionTool
from google.adk.tools.mcp_tool import McpToolset, StdioConnectionParams
from mcp import StdioServerParameters

from shopbench.config.settings import PROJECT_ROOT, get_settings
from shopbench.mcp_server.hardware_catalog_mcp import (
    get_hardware_sku_details,
    search_hardware_and_lumber_catalog,
)

MCP_SERVER_SCRIPT = (
    Path(__file__).resolve().parents[1] / "mcp_server" / "hardware_catalog_mcp.py"
)


def build_hardware_catalog_tools(*, use_mcp: bool | None = None) -> list[Any]:
    """Return hardware catalog tools backed by `McpToolset` (stdio) or direct `FunctionTool`s.

    Controlled by `USE_MCP_CATALOG` in `ShopBenchSettings` (defaults to `True`), with a clean
    direct-function fallback when `use_mcp=False` for fast isolated unit tests or restricted
    serverless sandboxes without subprocess stdio.
    """
    settings = get_settings()
    enable_mcp = settings.use_mcp_catalog if use_mcp is None else use_mcp

    if not enable_mcp:
        return [
            FunctionTool(search_hardware_and_lumber_catalog),
            FunctionTool(get_hardware_sku_details),
        ]

    env_vars = {
        "PATH": os.environ.get("PATH", ""),
        "PYTHONPATH": str(PROJECT_ROOT),
        "CATALOG_DATA_PATH": settings.catalog_data_path,
        "LOG_LEVEL": settings.log_level,
    }
    server_params = StdioServerParameters(
        command=sys.executable,
        args=[str(MCP_SERVER_SCRIPT)],
        env=env_vars,
    )
    toolset = McpToolset(
        connection_params=StdioConnectionParams(
            server_params=server_params,
            timeout=15.0,
        ),
        tool_filter=[
            "search_hardware_and_lumber_catalog",
            "get_hardware_sku_details",
        ],
    )
    return [toolset]
