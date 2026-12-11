"""ShopBench — Weekend DIY & Woodworking Project Engineer (ADK-Python Package).

Exports `agent`, `root_agent`, and `app` at the package root so `adk web`,
`adk api_server`, and `adk eval` discover the application out of the box.
"""

from . import agent
from .agent import app, create_shopbench_app, create_shopbench_foreman, root_agent

__all__ = [
    "agent",
    "app",
    "create_shopbench_app",
    "create_shopbench_foreman",
    "root_agent",
]
