"""ShopBench Studio Web UI package — FastAPI server, SSE agent bridge, and Material 3 frontend."""

from __future__ import annotations

from typing import Any

__all__ = ["app", "create_ui_app", "main"]


def __getattr__(name: str) -> Any:
    if name in __all__:
        from shopbench.ui import server

        return getattr(server, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
