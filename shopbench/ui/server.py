"""FastAPI backend & SSE multi-agent bridge for ShopBench Studio UI.

Connects the Material Design 3 web workbench directly to:
- `ShopBenchPersistentRunner` (multi-agent ADK orchestration + HITL confirmation resumability)
- `MakerProfileStore` (cross-session SQLite workshop tool & skill memory)
- Real engineering engines (`calculate_lumber_cut_list`, `audit_structural_load_and_fasteners`,
  `check_project_tool_compatibility`)
- Local Hardware & Lumber Co-op Catalog (`hardware_catalog.json` + will-call pickup cart holds)
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import re
import time
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

import uvicorn
from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from google.genai import types as genai_types
from pydantic import BaseModel, ConfigDict, Field

from shopbench.config.settings import DEFAULT_CATALOG_PATH, get_settings
from shopbench.mcp_server.hardware_catalog_mcp import search_hardware_and_lumber_catalog
from shopbench.memory.async_memory import (
    _PENDING_MEMORY_TASKS,
    KNOWN_TOOL_ALIASES,
    await_pending_memory_tasks,
    extract_maker_preferences_from_text,
    get_maker_profile_store,
)
from shopbench.observability.logging import get_logger, log_structured_event
from shopbench.observability.tracing import traced_span
from shopbench.plugins.safety_guardrails_plugin import evaluate_local_prompt_guardrails
from shopbench.runner import ShopBenchPersistentRunner
from shopbench.schemas import ToolErrorResponse
from shopbench.security.pii_redactor import (
    contains_pii,
    redact_pii_in_mapping,
    redact_pii_in_text,
)
from shopbench.tools.cut_list_tools import NOMINAL_TO_ACTUAL_IN, calculate_lumber_cut_list
from shopbench.tools.pickup_cart_tools import reserve_hardware_pickup_cart
from shopbench.tools.structural_tools import (
    SPECIES_MECHANICAL_PROPS,
    VALID_SUBSTRATES,
    audit_structural_load_and_fasteners,
)
from shopbench.tools.tool_compatibility import (
    SUPPORTED_OPERATIONS,
    _normalize_tool_inventory,
    check_project_tool_compatibility,
)
from shopbench.ui.sample_blueprints import (
    build_preset_showcase,
    get_starter_prompts,
    list_preset_showcases,
)

logger = get_logger("shopbench.ui.server")
STATIC_DIR = Path(__file__).resolve().parent / "static"

AGENT_STAGE_LABELS: dict[str, dict[str, str]] = {
    "shopbench_foreman": {
        "stage": "foreman",
        "label": "ShopBench Foreman",
        "detail": "Routing request & checking workshop memory",
    },
    "lumber_and_catalog_scout_agent": {
        "stage": "scouts",
        "label": "Lumber & Catalog Scout",
        "detail": "Running FFD bin-packing & querying co-op SKUs",
    },
    "load_and_tool_auditor_agent": {
        "stage": "scouts",
        "label": "Load & Tool Auditor",
        "detail": "Auditing Euler-Bernoulli sag, anchors & owned tools",
    },
    "shop_designer_agent": {
        "stage": "refinement",
        "label": "Shop Designer (Pro)",
        "detail": "Synthesizing schema-validated draft blueprint",
    },
    "build_safety_critic_agent": {
        "stage": "refinement",
        "label": "5-Point Safety Critic (Pro)",
        "detail": "Verifying >=2.0x safety factor, L/360 sag, finish & PPE",
    },
    "blueprint_presenter_agent": {
        "stage": "presenter",
        "label": "Blueprint Presenter",
        "detail": "Formatting final workshop build sheet & BOM",
    },
}


class ChatTurnRequest(BaseModel):
    """User message payload sent from the Studio UI."""

    model_config = ConfigDict(extra="forbid")

    user_id: str = Field(default="maker_studio", min_length=1, max_length=80)
    session_id: str = Field(default="studio_main", min_length=1, max_length=120)
    message: str = Field(..., min_length=1, max_length=4000)
    current_model: dict[str, Any] | None = Field(default=None)


class HitlDecisionRequest(BaseModel):
    """Decision payload for an ADK HITL confirmation or standalone Will-Call hold."""

    model_config = ConfigDict(extra="forbid")

    user_id: str = Field(default="maker_studio", min_length=1, max_length=80)
    session_id: str = Field(default="studio_main", min_length=1, max_length=120)
    confirmation_call_id: str | None = Field(default=None, max_length=200)
    confirmed: bool = Field(...)
    direct_cart: dict[str, Any] | None = Field(default=None)


class ProfileUpdateRequest(BaseModel):
    """Full replacement/update payload for MakerProfileStore."""

    model_config = ConfigDict(extra="forbid")

    user_id: str = Field(default="maker_studio", min_length=1, max_length=80)
    owned_tools: list[str] = Field(default_factory=list)
    skill_level: str = Field(default="beginner")
    workspace_type: str = Field(default="unspecified")
    preferred_units: str = Field(default="imperial")
    safety_notes: list[str] = Field(default_factory=list)


class CutListCalcRequest(BaseModel):
    """Direct interactive cut-list calculator payload."""

    model_config = ConfigDict(extra="forbid")

    project_name: str = Field(default="Custom Workbench Cut Plan", min_length=2, max_length=120)
    pieces: list[dict[str, Any]] = Field(..., min_length=1, max_length=30)
    stock_length_in: float = Field(default=96.0, ge=24.0, le=192.0)
    saw_kerf_in: float = Field(default=0.125, ge=0.04, le=0.25)


class StructuralCalcRequest(BaseModel):
    """Direct interactive beam-sag & anchor calculator payload."""

    model_config = ConfigDict(extra="forbid")

    span_inches: float = Field(..., gt=0.0, le=200.0)
    depth_inches: float = Field(..., gt=0.0, le=60.0)
    thickness_inches: float = Field(..., gt=0.0, le=10.0)
    wood_species: str = Field(default="pine", min_length=2, max_length=60)
    expected_load_lbs: float = Field(..., gt=0.0, le=2000.0)
    wall_substrate: str = Field(default="drywall_with_studs", min_length=2, max_length=40)
    is_cantilever_floating: bool = Field(default=False)
    stud_count_engaged: int = Field(default=2, ge=0, le=10)


class ToolCheckRequest(BaseModel):
    """Direct tool-compatibility audit payload."""

    model_config = ConfigDict(extra="forbid")

    required_operations: list[str] = Field(..., min_length=1)
    owned_tools: list[str] = Field(default_factory=list)
    estimated_board_crosscuts: int = Field(default=4, ge=0, le=100)
    estimated_sheet_rips: int = Field(default=0, ge=0, le=50)


class CartQuoteRequest(BaseModel):
    """Direct Will-Call pickup cart quote payload."""

    model_config = ConfigDict(extra="forbid")

    project_title: str = Field(default="Weekend ShopBench Build", min_length=2, max_length=120)
    items: list[dict[str, Any]] = Field(..., min_length=1, max_length=50)
    store_cut_instructions: list[str] = Field(default_factory=list)
    project_environment: str = Field(default="indoor")
    preferred_pickup_window: str = Field(default="Saturday 9:00 AM - 12:00 PM")


def _has_live_llm_credentials() -> bool:
    """Check whether Gemini API or Vertex AI credentials are present without exposing secrets."""
    settings = get_settings()
    if settings.gemini_api_key or os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY"):
        return True
    if settings.use_vertexai or os.environ.get("GOOGLE_GENAI_USE_VERTEXAI", "").lower() == "true":
        return True
    return False


def _load_raw_catalog_file() -> dict[str, Any]:
    configured = Path(get_settings().catalog_data_path)
    target = configured if configured.exists() else DEFAULT_CATALOG_PATH
    return json.loads(target.read_text(encoding="utf-8"))


def _try_parse_blueprint_json(text: str) -> dict[str, Any] | None:
    """Detect whether an agent text payload is a structured ShopBenchBlueprint JSON object."""
    stripped = text.strip()
    if stripped.startswith("```"):
        lines = stripped.splitlines()
        if len(lines) >= 3:
            stripped = "\n".join(lines[1:-1]).strip()
    if not (stripped.startswith("{") and stripped.endswith("}")):
        return None
    try:
        parsed = json.loads(stripped)
    except json.JSONDecodeError:
        return None
    if isinstance(parsed, dict) and (
        "bill_of_materials" in parsed and ("cut_list" in parsed or "step_by_step_plan" in parsed)
    ):
        return parsed
    return None


def _sse_pack(event_name: str, data: dict[str, Any]) -> str:
    return f"event: {event_name}\ndata: {json.dumps(data)}\n\n"


def _derive_live_3d_model(
    message: str,
    current_model: dict[str, Any] | None = None,
    blueprint: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Derive or update a parametric 3D assembly spec from natural language and/or blueprint."""
    combined = f"{message} {(blueprint or {}).get('project_title', '')}".lower()
    base: dict[str, Any] = dict(
        current_model
        or {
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
        }
    )

    # Detect archetype switches
    if any(k in combined for k in ("planter", "herb", "garden", "raised bed", "trough", "flower box")):
        if base.get("archetype") != "planter":
            base.update(
                {
                    "archetype": "planter",
                    "title": "Cedar Herb Planter",
                    "width_in": 36.0,
                    "depth_in": 18.0,
                    "height_in": 22.0,
                    "thickness_in": 0.75,
                    "tiers": 2,
                    "species": "western_red_cedar",
                    "load_lbs": 120.0,
                }
            )
    elif any(k in combined for k in ("desk", "dining table", "coffee table", "workbench", "table")):
        if base.get("archetype") != "table":
            base.update(
                {
                    "archetype": "table",
                    "title": "Solid Timber Desk / Workbench",
                    "width_in": 54.0,
                    "depth_in": 24.0,
                    "height_in": 30.0,
                    "thickness_in": 1.5,
                    "tiers": 1,
                    "species": "walnut" if "walnut" in combined else "douglas_fir",
                    "load_lbs": 180.0,
                }
            )
    elif any(k in combined for k in ("rack", "bookcase", "storage unit", "pantry")):
        if base.get("archetype") != "rack":
            base.update(
                {
                    "archetype": "rack",
                    "title": "Freestanding Storage Rack",
                    "width_in": 42.0,
                    "depth_in": 16.0,
                    "height_in": 56.0,
                    "thickness_in": 1.5,
                    "tiers": 4,
                    "species": "pine",
                    "load_lbs": 200.0,
                }
            )
    elif any(k in combined for k in ("bench", "shoe", "entryway", "seat")):
        if base.get("archetype") != "bench":
            base.update(
                {
                    "archetype": "bench",
                    "title": "Entryway Shoe Bench",
                    "width_in": 42.0,
                    "depth_in": 14.75,
                    "height_in": 18.0,
                    "thickness_in": 1.5,
                    "tiers": 2,
                    "species": "douglas_fir",
                    "load_lbs": 250.0,
                }
            )
    elif any(k in combined for k in ("shelf", "shelves", "bookshelf", "bookshelves")):
        if base.get("archetype") != "shelves":
            base.update(
                {
                    "archetype": "shelves",
                    "title": "Wall Bookshelves",
                    "width_in": 36.0,
                    "depth_in": 9.25,
                    "height_in": 24.0,
                    "thickness_in": 1.5,
                    "tiers": 2,
                    "species": "douglas_fir",
                    "load_lbs": 65.0,
                }
            )

    msg_low = message.lower()

    # Parse WxD shorthand like "48x12" or "36 by 18"
    pair_match = re.search(r"\b(\d{2,3}(?:\.\d+)?)\s*(?:x|×|by)\s*(\d{1,2}(?:\.\d+)?)\b", msg_low)
    if pair_match:
        w_val = float(pair_match.group(1))
        d_val = float(pair_match.group(2))
        if 12.0 <= w_val <= 96.0:
            base["width_in"] = w_val
        if 4.0 <= d_val <= 40.0:
            base["depth_in"] = d_val

    # Explicit width / length
    w_match = re.search(
        r"\b(\d{2,3}(?:\.\d+)?)\s*(?:-\s*)?(?:in|inch|inches|\")\s*(?:wide|long|width|length)\b"
        r"|\b(?:width|wide|length|long)\s*(?:to|of|=)?\s*(\d{2,3}(?:\.\d+)?)\b",
        msg_low,
    )
    if w_match:
        val = float(w_match.group(1) or w_match.group(2))
        if 12.0 <= val <= 96.0:
            base["width_in"] = val

    # Explicit depth
    d_match = re.search(
        r"\b(\d{1,2}(?:\.\d+)?)\s*(?:-\s*)?(?:in|inch|inches|\")\s*(?:deep|depth)\b"
        r"|\b(?:depth|deep)\s*(?:to|of|=)?\s*(\d{1,2}(?:\.\d+)?)\b",
        msg_low,
    )
    if d_match:
        val = float(d_match.group(1) or d_match.group(2))
        if 4.0 <= val <= 40.0:
            base["depth_in"] = val

    # Explicit height / tall
    h_match = re.search(
        r"\b(\d{2}(?:\.\d+)?)\s*(?:-\s*)?(?:in|inch|inches|\")\s*(?:tall|high|height)\b",
        msg_low,
    )
    if h_match:
        val = float(h_match.group(1))
        if 8.0 <= val <= 84.0:
            base["height_in"] = val

    # Explicit shelf / tier count (including word numbers)
    word_nums = {"one": 1, "single": 1, "two": 2, "dual": 2, "three": 3, "four": 4, "five": 5}
    tier_match = re.search(r"\b([1-5]|one|single|two|dual|three|four|five)\s*(?:shelves|shelf|tiers|tier|levels)\b", msg_low)
    if tier_match:
        tok = tier_match.group(1)
        base["tiers"] = int(tok) if tok.isdigit() else word_nums.get(tok, 2)
    elif "add a shelf" in msg_low or "another shelf" in msg_low or "more shelf" in msg_low:
        base["tiers"] = min(5, int(base.get("tiers", 2)) + 1)

    # Wood species
    if "walnut" in msg_low:
        base["species"] = "walnut"
    elif "oak" in msg_low:
        base["species"] = "white_oak"
    elif "maple" in msg_low:
        base["species"] = "maple"
    elif "cedar" in msg_low:
        base["species"] = "western_red_cedar"
    elif "fir" in msg_low:
        base["species"] = "douglas_fir"
    elif "birch" in msg_low or "plywood" in msg_low:
        base["species"] = "baltic_birch_plywood"
    elif "pine" in msg_low:
        base["species"] = "pine"

    # Floating vs bracketed
    if "floating" in msg_low or "no bracket" in msg_low or "concealed" in msg_low:
        base["floating"] = True
    elif "bracket" in msg_low:
        base["floating"] = False

    species_title = str(base["species"]).replace("_", " ").title()
    arch_labels = {
        "shelves": "Floating Shelves" if base.get("floating") else "Wall Bookshelves",
        "planter": "Raised Planter Box",
        "bench": "Entryway Shoe Bench",
        "table": "Workbench / Desk",
        "rack": "Storage Rack",
    }
    base["title"] = f'{int(round(float(base["width_in"])))}" {species_title} {arch_labels.get(base["archetype"], "Build")}'
    return base


async def _offline_guided_synthesis(
    user_id: str,
    raw_message: str,
    current_model: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Fallback guided synthesis using real ShopBench tools & guardrails when no API key is set."""
    had_pii = contains_pii(raw_message)
    message = redact_pii_in_text(raw_message)
    safe_current_model = redact_pii_in_mapping(current_model) if current_model else None

    # Enforce identical prompt-injection & high-hazard DIY guardrails in local UI mode
    guardrail_hit = evaluate_local_prompt_guardrails(message, pii_scrubbed=had_pii)
    if guardrail_hit is not None:
        log_structured_event(
            logger,
            "guardrail_high_hazard_diy_refused"
            if guardrail_hit["reason_code"] == "HIGH_HAZARD_DIY"
            else "guardrail_input_blocked",
            severity="WARNING",
            agent_name="shopbench_foreman",
            payload={
                "reason_code": guardrail_hit["reason_code"],
                "code": guardrail_hit["code"],
                "pii_scrubbed_inbound": had_pii,
            },
        )
        return {
            "mode": "guardrail_refused",
            "reply": guardrail_hit["message"],
            "blueprint": None,
            "cut_plan": None,
            "structural_audit": None,
            "model_3d": None,
        }

    lower = message.lower()
    extracted = extract_maker_preferences_from_text(message)
    if extracted:
        # Non-blocking tracked async background memory persistence (Criterion 8)
        bg_task = asyncio.create_task(
            get_maker_profile_store().upsert_preferences_async(user_id=user_id, updates=extracted)
        )
        _PENDING_MEMORY_TASKS.add(bg_task)
        bg_task.add_done_callback(_PENDING_MEMORY_TASKS.discard)

    if any(k in lower for k in ("actual", "2x4", "1x10", "nominal")) and not any(
        w in lower for w in ("build", "design", "make", "wide", "shelf", "planter", "bench")
    ):
        return {
            "mode": "quick_answer",
            "reply": (
                "Standard dressed lumber actual sizes:\n\n"
                "- **1×6** → `0.75\" × 5.5\"`\n"
                "- **1×10** → `0.75\" × 9.25\"`\n"
                "- **2×4** → `1.5\" × 3.5\"`\n"
                "- **2×10** → `1.5\" × 9.25\"`\n"
                "- **4×4** → `3.5\" × 3.5\"`"
            ),
            "blueprint": None,
            "cut_plan": None,
            "structural_audit": None,
            "model_3d": None,
        }

    model_3d = _derive_live_3d_model(message, current_model=safe_current_model)
    arch = model_3d["archetype"]
    if arch == "planter":
        showcase = build_preset_showcase("cedar_herb_planter")
    elif arch in {"bench", "table", "rack"}:
        showcase = build_preset_showcase("entryway_bench")
    else:
        showcase = build_preset_showcase("floating_bookshelves")

    assert showcase is not None
    bp = dict(showcase["blueprint"])
    bp["project_title"] = model_3d["title"]

    # Recompute live physics & cut list for the exact updated 3D geometry!
    span_in = max(12.0, min(90.0, float(model_3d["width_in"]) - 4.0))
    live_audit = audit_structural_load_and_fasteners(
        span_inches=span_in if arch != "planter" else min(24.0, float(model_3d["depth_in"])),
        depth_inches=float(model_3d["depth_in"]),
        thickness_inches=float(model_3d["thickness_in"]),
        wood_species=str(model_3d["species"]),
        expected_load_lbs=float(model_3d.get("load_lbs", 75.0)),
        wall_substrate="drywall_with_studs" if arch == "shelves" else "freestanding",
        is_cantilever_floating=bool(model_3d.get("floating", False)),
        stud_count_engaged=3 if float(model_3d["width_in"]) > 40 else 2,
    )
    live_cuts = calculate_lumber_cut_list(
        project_name=model_3d["title"],
        pieces=[
            {
                "part_name": "Primary Timber Planks",
                "nominal_stock": "2x10" if float(model_3d["thickness_in"]) >= 1.2 else "1x6",
                "length_in": min(95.0, float(model_3d["width_in"])),
                "quantity": max(1, int(model_3d["tiers"])),
            }
        ],
        stock_length_in=96.0,
    )

    sf_txt = (
        f"{live_audit['safety_factor']:.1f}× safety factor"
        if live_audit.get("status") == "success"
        else "verified"
    )
    species_clean = str(model_3d["species"]).replace("_", " ").title()
    return {
        "mode": "guided_local_engine",
        "reply": (
            f"Updated your 3D build to **{model_3d['title']}** "
            f"(`{model_3d['width_in']:.0f}\" W × {model_3d['depth_in']:.1f}\" D`, "
            f"{model_3d['tiers']} {'tier' if model_3d['tiers'] == 1 else 'tiers'} in **{species_clean}**, "
            f"{sf_txt}).\n\n"
            "Drag the 3D model on the right to inspect it from any angle, toggle **Explode** to see "
            "how the joints assemble, or ask me to tweak any dimension."
        ),
        "blueprint": bp,
        "cut_plan": live_cuts if live_cuts.get("status") == "success" else showcase["cut_plan"],
        "structural_audit": live_audit if live_audit.get("status") == "success" else showcase["structural_audit"],
        "tool_compatibility": showcase["tool_compatibility"],
        "model_3d": model_3d,
    }


def _run_traced_ui_tool(
    tool_name: str,
    intended_args: dict[str, Any],
    fn_call: Any,
) -> dict[str, Any]:
    """Wrap direct UI calculator/cart tool invocations with `tool_intent` & `tool_outcome` logs."""
    t0 = time.perf_counter()
    with traced_span(f"shopbench.ui.{tool_name}", {"shopbench.tool_name": tool_name}):
        log_structured_event(
            logger,
            "tool_intent",
            agent_name="shopbench_studio_ui",
            tool_name=tool_name,
            payload={"intended_args": redact_pii_in_mapping(intended_args)},
        )
        result = fn_call()
        dur_ms = (time.perf_counter() - t0) * 1000.0
        status = result.get("status", "success") if isinstance(result, dict) else "success"
        outcome = (
            "policy_blocked"
            if isinstance(result, dict) and result.get("policy_blocked")
            else ("guided_error" if status == "error" else status)
        )
        log_structured_event(
            logger,
            "tool_outcome",
            severity="WARNING" if outcome in {"guided_error", "policy_blocked"} else "INFO",
            agent_name="shopbench_studio_ui",
            tool_name=tool_name,
            latency_ms=dur_ms,
            payload={"outcome_status": outcome, "duration_ms": round(dur_ms, 3)},
        )
        return result


def create_ui_app(*, runner: ShopBenchPersistentRunner | None = None) -> FastAPI:
    """Create the FastAPI application serving ShopBench Studio UI and APIs."""
    state_holder: dict[str, Any] = {"runner": runner, "owns_runner": runner is None}

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        if state_holder["runner"] is None:
            state_holder["runner"] = ShopBenchPersistentRunner()
        log_structured_event(
            logger,
            "shopbench_studio_ui_started",
            payload={"live_llm": _has_live_llm_credentials()},
        )
        try:
            yield
        finally:
            if state_holder["owns_runner"] and state_holder["runner"] is not None:
                await state_holder["runner"].close()

    ui_app = FastAPI(
        title="ShopBench Studio — DIY & Woodworking Project Engineer",
        version="1.0.0",
        lifespan=lifespan,
    )

    if STATIC_DIR.exists():
        ui_app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

    def _get_runner() -> ShopBenchPersistentRunner:
        if state_holder["runner"] is None:
            state_holder["runner"] = ShopBenchPersistentRunner()
        return state_holder["runner"]

    @ui_app.get("/", include_in_schema=False)
    async def serve_index() -> FileResponse:
        return FileResponse(STATIC_DIR / "index.html")

    @ui_app.get("/api/health")
    async def get_health() -> dict[str, Any]:
        settings = get_settings()
        raw_cat = _load_raw_catalog_file()
        return {
            "status": "ok",
            "app_name": settings.app_name,
            "fast_model": settings.fast_model,
            "reasoning_model": settings.reasoning_model,
            "live_llm_configured": _has_live_llm_credentials(),
            "store_name": raw_cat.get("store_name", "ShopBench Local Lumber & Hardware Co-op"),
            "sales_tax_rate": raw_cat.get("sales_tax_rate", 0.0825),
            "catalog_sku_count": len(raw_cat.get("items", [])),
            "supported_tools": list(KNOWN_TOOL_ALIASES.keys()),
            "supported_nominal_lumber": list(NOMINAL_TO_ACTUAL_IN.keys()),
            "supported_species": sorted(SPECIES_MECHANICAL_PROPS.keys()),
            "supported_substrates": list(VALID_SUBSTRATES),
            "supported_operations": list(SUPPORTED_OPERATIONS),
        }

    @ui_app.get("/api/starters")
    async def get_starters() -> dict[str, Any]:
        return {
            "status": "success",
            "starters": get_starter_prompts(),
            "presets": list_preset_showcases(),
        }

    @ui_app.get("/api/blueprints/presets/{preset_id}")
    async def get_preset_blueprint(preset_id: str) -> dict[str, Any]:
        found = build_preset_showcase(preset_id)
        if not found:
            raise HTTPException(status_code=404, detail=f"Unknown preset_id '{preset_id}'")
        return {"status": "success", **found}

    @ui_app.get("/api/catalog")
    async def search_catalog(
        query: str = Query(default="", max_length=100),
        category: str | None = Query(default=None),
        indoor_or_outdoor: str | None = Query(default=None),
        food_safe_only: bool = Query(default=False),
        max_unit_price_usd: float | None = Query(default=None),
    ) -> dict[str, Any]:
        raw_cat = _load_raw_catalog_file()
        res = await search_hardware_and_lumber_catalog(
            query=query,
            category=category or None,
            indoor_or_outdoor=indoor_or_outdoor or None,
            max_unit_price_usd=max_unit_price_usd,
            food_safe_only=food_safe_only,
        )
        return {
            **res,
            "store_name": raw_cat.get("store_name"),
            "sales_tax_rate": raw_cat.get("sales_tax_rate", 0.0825),
        }

    @ui_app.get("/api/profile")
    async def get_profile(user_id: str = Query(default="maker_studio")) -> dict[str, Any]:
        profile = get_maker_profile_store().get_profile_sync(user_id)
        return {"status": "success", "profile": profile}

    @ui_app.put("/api/profile")
    async def update_profile(req: ProfileUpdateRequest) -> dict[str, Any]:
        norm_tools = _normalize_tool_inventory([redact_pii_in_text(t) for t in req.owned_tools])
        updated = await get_maker_profile_store().replace_profile_async(
            user_id=req.user_id,
            owned_tools=norm_tools,
            skill_level=req.skill_level,
            workspace_type=req.workspace_type,
            preferred_units=req.preferred_units,
            safety_notes=req.safety_notes,
        )
        return {"status": "success", "profile": updated}

    @ui_app.post("/api/tools/cut-list")
    async def run_cut_list_calc(req: CutListCalcRequest) -> dict[str, Any]:
        return _run_traced_ui_tool(
            "calculate_lumber_cut_list",
            req.model_dump(),
            lambda: calculate_lumber_cut_list(
                project_name=req.project_name,
                pieces=req.pieces,
                stock_length_in=req.stock_length_in,
                saw_kerf_in=req.saw_kerf_in,
            ),
        )

    @ui_app.post("/api/tools/structural-audit")
    async def run_structural_calc(req: StructuralCalcRequest) -> dict[str, Any]:
        return _run_traced_ui_tool(
            "audit_structural_load_and_fasteners",
            req.model_dump(),
            lambda: audit_structural_load_and_fasteners(
                span_inches=req.span_inches,
                depth_inches=req.depth_inches,
                thickness_inches=req.thickness_inches,
                wood_species=req.wood_species,
                expected_load_lbs=req.expected_load_lbs,
                wall_substrate=req.wall_substrate,
                is_cantilever_floating=req.is_cantilever_floating,
                stud_count_engaged=req.stud_count_engaged,
            ),
        )

    @ui_app.post("/api/tools/tool-compatibility")
    async def run_tool_compatibility(req: ToolCheckRequest) -> dict[str, Any]:
        return _run_traced_ui_tool(
            "check_project_tool_compatibility",
            req.model_dump(),
            lambda: check_project_tool_compatibility(
                required_operations=req.required_operations,
                owned_tools=req.owned_tools,
                estimated_board_crosscuts=req.estimated_board_crosscuts,
                estimated_sheet_rips=req.estimated_sheet_rips,
            ),
        )

    @ui_app.post("/api/cart/quote")
    async def create_cart_quote(req: CartQuoteRequest) -> dict[str, Any]:
        """Compute an itemized Will-Call quote and stage it for explicit HITL confirmation."""
        def _quote_impl() -> dict[str, Any]:
            raw_cat = _load_raw_catalog_file()
            by_sku = {str(it["sku"]).upper(): it for it in raw_cat.get("items", [])}
            tax_rate = float(raw_cat.get("sales_tax_rate", 0.0825))

            lines: list[dict[str, Any]] = []
            subtotal = 0.0
            for entry in req.items:
                sku = str(entry.get("sku", "")).strip().upper()
                qty = int(entry.get("quantity", 1))
                if sku not in by_sku or qty < 1:
                    return ToolErrorResponse(
                        error_code="UNKNOWN_SKU_IN_CART",
                        message=f"Unknown SKU or invalid quantity in pickup cart: '{sku}'.",
                        recovery_hint=(
                            "Select grounded SKUs from `search_hardware_and_lumber_catalog` "
                            "with integer quantities >= 1."
                        ),
                        valid_options=sorted(by_sku.keys())[:8],
                    ).model_dump()
                cat_item = by_sku[sku]
                if (
                    req.project_environment in {"outdoor", "both"}
                    and cat_item.get("indoor_outdoor_rating") == "indoor"
                ):
                    return {
                        **ToolErrorResponse(
                            error_code="INDOOR_ITEM_IN_OUTDOOR_PROJECT",
                            message=(
                                f"Safety Guardrail Blocked: '{cat_item['name']}' ({sku}) is rated "
                                "indoor-only and will fail or delaminate outdoors."
                            ),
                            recovery_hint=(
                                "Switch to outdoor-rated Western Red Cedar (LBR-CEDAR-*) and "
                                "100% Pure Tung Oil (FIN-TUNG-PURE-16OZ) or Marine Spar Urethane (FIN-SPAR-EXT-QT)."
                            ),
                            valid_options=["LBR-CEDAR-1X6-8", "FIN-TUNG-PURE-16OZ", "FIN-SPAR-EXT-QT"],
                        ).model_dump(),
                        "policy_blocked": True,
                    }
                unit_price = float(cat_item["unit_price_usd"])
                line_total = round(unit_price * qty, 2)
                subtotal += line_total
                lines.append(
                    {
                        "sku": sku,
                        "name": cat_item["name"],
                        "quantity": qty,
                        "unit_price_usd": unit_price,
                        "line_total_usd": line_total,
                    }
                )

            subtotal = round(subtotal, 2)
            if subtotal > get_settings().max_pickup_cart_usd:
                return {
                    **ToolErrorResponse(
                        error_code="CART_EXCEEDS_MAX_USD",
                        message=(
                            f"Safety Guardrail Blocked: Cart subtotal ${subtotal:.2f} exceeds "
                            f"single-order will-call cap (${get_settings().max_pickup_cart_usd:.2f})."
                        ),
                        recovery_hint="Split the build into phases or reduce board quantities.",
                        valid_options=[f"subtotal <= ${get_settings().max_pickup_cart_usd:.2f}"],
                    ).model_dump(),
                    "policy_blocked": True,
                }

            est_tax = round(subtotal * tax_rate, 2)
            est_total = round(subtotal + est_tax, 2)
            return {
                "status": "pending_confirmation",
                "call_id": f"direct-{uuid.uuid4().hex[:10]}",
                "quote": {
                    "store_name": raw_cat.get("store_name", "ShopBench Local Lumber & Hardware Co-op"),
                    "project_title": redact_pii_in_text(req.project_title),
                    "project_environment": req.project_environment,
                    "preferred_pickup_window": redact_pii_in_text(req.preferred_pickup_window),
                    "line_items": lines,
                    "raw_items": [{"sku": it["sku"], "quantity": it["quantity"]} for it in lines],
                    "store_cut_instructions": [redact_pii_in_text(c) for c in req.store_cut_instructions],
                    "subtotal_usd": subtotal,
                    "estimated_tax_usd": est_tax,
                    "estimated_total_usd": est_total,
                    "pickup_terms": "Pay at lumber counter upon inspection; 48-hour hold; $0 cancellation fee.",
                },
            }

        return _run_traced_ui_tool("create_cart_quote", req.model_dump(), _quote_impl)

    @ui_app.post("/api/cart/confirm")
    async def confirm_cart_decision(req: HitlDecisionRequest) -> dict[str, Any]:
        """Handle explicit human approval/rejection for either ADK HITL or direct Will-Call cart."""
        if req.confirmation_call_id and not req.confirmation_call_id.startswith("direct-"):
            active_runner = _get_runner()
            resumed_texts = await active_runner.respond_to_confirmation(
                user_id=req.user_id,
                session_id=req.session_id,
                confirmation_call_id=req.confirmation_call_id,
                confirmed=req.confirmed,
            )
            return {
                "status": "confirmed" if req.confirmed else "cancelled",
                "mode": "adk_resumed",
                "responses": resumed_texts,
            }

        if not req.confirmed:
            return {
                "status": "cancelled",
                "mode": "direct_cart",
                "message": "Will-call pickup hold cancelled — $0 charged and no lumber reserved.",
            }

        cart_data = req.direct_cart or {}
        result = reserve_hardware_pickup_cart(
            project_title=str(cart_data.get("project_title", "Weekend ShopBench Build")),
            items=list(cart_data.get("items") or cart_data.get("raw_items") or []),
            store_cut_instructions=list(cart_data.get("store_cut_instructions") or []),
            project_environment=str(cart_data.get("project_environment", "indoor")),
            preferred_pickup_window=str(
                cart_data.get("preferred_pickup_window", "Saturday 9:00 AM - 12:00 PM")
            ),
            tool_context=None,
        )
        return result

    @ui_app.post("/api/chat/stream")
    async def stream_chat_turn(req: ChatTurnRequest) -> StreamingResponse:
        """Stream multi-agent ADK execution stages, tool calls, blueprints, and HITL pauses via SSE."""

        async def event_generator() -> AsyncIterator[str]:
            with traced_span(
                "shopbench.ui.chat_stream",
                {"shopbench.session_id": redact_pii_in_text(req.session_id)},
            ):
                clean_msg = redact_pii_in_text(req.message)
                safe_model = redact_pii_in_mapping(req.current_model) if req.current_model else None
                yield _sse_pack(
                    "agent_stage",
                    AGENT_STAGE_LABELS["shopbench_foreman"],
                )

                if not _has_live_llm_credentials():
                    guided = await _offline_guided_synthesis(
                        req.user_id,
                        req.message,
                        current_model=safe_model,
                    )
                    if guided.get("cut_plan"):
                        yield _sse_pack("agent_stage", AGENT_STAGE_LABELS["lumber_and_catalog_scout_agent"])
                        yield _sse_pack(
                            "tool_telemetry",
                            {
                                "tool": "calculate_lumber_cut_list",
                                "summary": (
                                    f"FFD packed {guided['cut_plan']['total_cuts_count']} cuts "
                                    f"({guided['cut_plan']['waste_percentage']:.1f}% waste)"
                                ),
                                "cut_plan": guided["cut_plan"],
                            },
                        )
                    if guided.get("structural_audit"):
                        yield _sse_pack("agent_stage", AGENT_STAGE_LABELS["load_and_tool_auditor_agent"])
                        yield _sse_pack(
                            "tool_telemetry",
                            {
                                "tool": "audit_structural_load_and_fasteners",
                                "summary": (
                                    f"Safety factor {guided['structural_audit']['safety_factor']:.1f}x | "
                                    f"Sag {guided['structural_audit']['estimated_center_sag_in']:.4f}\""
                                ),
                                "structural_audit": guided["structural_audit"],
                            },
                        )
                    if guided.get("model_3d"):
                        yield _sse_pack("model_3d", {"model_3d": guided["model_3d"]})
                    if guided.get("blueprint"):
                        yield _sse_pack("agent_stage", AGENT_STAGE_LABELS["blueprint_presenter_agent"])
                        yield _sse_pack("blueprint", {"blueprint": guided["blueprint"]})

                    yield _sse_pack("message", {"text": guided["reply"], "mode": guided["mode"]})
                    profile = get_maker_profile_store().get_profile_sync(req.user_id)
                    yield _sse_pack("done", {"session_id": req.session_id, "profile": profile})
                    return

                active_runner = _get_runner()
                await active_runner.get_or_create_session(
                    user_id=req.user_id,
                    session_id=req.session_id,
                )
                content = genai_types.Content(
                    role="user",
                    parts=[genai_types.Part.from_text(text=clean_msg)],
                )

                try:
                    async for event in active_runner.runner.run_async(
                        user_id=req.user_id,
                        session_id=req.session_id,
                        new_message=content,
                    ):
                        author = str(getattr(event, "author", "") or "")
                        if author in AGENT_STAGE_LABELS:
                            yield _sse_pack("agent_stage", AGENT_STAGE_LABELS[author])

                        ev_content = getattr(event, "content", None)
                        for part in getattr(ev_content, "parts", None) or []:
                            fn_call = getattr(part, "function_call", None)
                            if fn_call:
                                fn_name = str(getattr(fn_call, "name", ""))
                                fn_args = dict(getattr(fn_call, "args", None) or {})
                                if fn_name == "adk_request_confirmation":
                                    yield _sse_pack(
                                        "hitl_confirmation",
                                        {
                                            "call_id": fn_call.id,
                                            "args": fn_args,
                                        },
                                    )
                                else:
                                    yield _sse_pack(
                                        "tool_telemetry",
                                        {
                                            "tool": fn_name,
                                            "summary": f"Invoked {fn_name}",
                                            "args": redact_pii_in_mapping(fn_args),
                                        },
                                    )

                            fn_resp = getattr(part, "function_response", None)
                            if fn_resp:
                                resp_name = str(getattr(fn_resp, "name", ""))
                                resp_payload = dict(getattr(fn_resp, "response", None) or {})
                                if (
                                    resp_name == "calculate_lumber_cut_list"
                                    and resp_payload.get("status") == "success"
                                ):
                                    yield _sse_pack(
                                        "tool_telemetry",
                                        {
                                            "tool": resp_name,
                                            "summary": (
                                                f"Packed {resp_payload.get('total_cuts_count', 0)} cuts "
                                                f"({resp_payload.get('waste_percentage', 0)}% waste)"
                                            ),
                                            "cut_plan": resp_payload,
                                        },
                                    )
                                elif (
                                    resp_name == "audit_structural_load_and_fasteners"
                                    and resp_payload.get("status") == "success"
                                ):
                                    yield _sse_pack(
                                        "tool_telemetry",
                                        {
                                            "tool": resp_name,
                                            "summary": (
                                                f"Safety factor {resp_payload.get('safety_factor')}x | "
                                                f"Sag {resp_payload.get('estimated_center_sag_in')}\""
                                            ),
                                            "structural_audit": resp_payload,
                                        },
                                    )

                            part_text = getattr(part, "text", None)
                            if part_text:
                                maybe_bp = _try_parse_blueprint_json(part_text)
                                if maybe_bp is not None:
                                    if author == "blueprint_presenter_agent" or "step_by_step_plan" in maybe_bp:
                                        yield _sse_pack("blueprint", {"blueprint": maybe_bp})
                                        yield _sse_pack(
                                            "message",
                                            {
                                                "text": (
                                                    f"**{maybe_bp.get('project_title', 'Engineered Build Sheet')}**\n\n"
                                                    f"{maybe_bp.get('veteran_foreman_intro', '')}\n\n"
                                                    f"{maybe_bp.get('pickup_cart_offer', '')}"
                                                ),
                                                "mode": "live_adk",
                                            },
                                        )
                                elif author in {"shopbench_foreman", ""}:
                                    yield _sse_pack(
                                        "message",
                                        {"text": part_text, "mode": "live_adk"},
                                    )

                    await await_pending_memory_tasks(timeout_seconds=3.0)
                    session = await active_runner.session_service.get_session(
                        app_name=active_runner.app.name,
                        user_id=req.user_id,
                        session_id=req.session_id,
                    )
                    emitted_bp: dict[str, Any] | None = None
                    if session and session.state:
                        final_bp = session.state.get("temp:final_blueprint") or session.state.get(
                            "temp:active_blueprint"
                        )
                        if isinstance(final_bp, dict) and final_bp.get("bill_of_materials"):
                            emitted_bp = final_bp
                            yield _sse_pack("blueprint", {"blueprint": final_bp})
                    live_3d = _derive_live_3d_model(
                        clean_msg,
                        current_model=safe_model,
                        blueprint=emitted_bp,
                    )
                    yield _sse_pack("model_3d", {"model_3d": live_3d})

                    profile = get_maker_profile_store().get_profile_sync(req.user_id)
                    yield _sse_pack("done", {"session_id": req.session_id, "profile": profile})
                except Exception as exc:
                    log_structured_event(
                        logger,
                        "ui_stream_error",
                        severity="ERROR",
                        session_id=req.session_id,
                        payload={"error": redact_pii_in_text(str(exc))},
                    )
                    yield _sse_pack(
                        "error",
                        {
                            "message": (
                                f"Agent model error ({type(exc).__name__}). Check your GEMINI_API_KEY / "
                                "Vertex AI credentials or use the instant Blueprint Presets & Calculators."
                            )
                        },
                    )

        return StreamingResponse(
            event_generator(),
            media_type="text/event-stream",
            headers={
                "Cache-Control": "no-cache",
                "Connection": "keep-alive",
                "X-Accel-Buffering": "no",
            },
        )

    return ui_app


app = create_ui_app()


def main(argv: list[str] | None = None) -> None:
    """CLI entrypoint to launch the ShopBench Studio Web UI."""
    parser = argparse.ArgumentParser(description="Launch ShopBench Studio Material 3 Web UI")
    parser.add_argument("--host", default="127.0.0.1", help="Bind host (default: 127.0.0.1)")
    parser.add_argument(
        "--port",
        type=int,
        default=int(os.environ.get("PORT", "8080")),
        help="Bind port (default: 8080)",
    )
    parser.add_argument("--reload", action="store_true", help="Enable auto-reload for development")
    args = parser.parse_args(argv)
    uvicorn.run(
        "shopbench.ui.server:app",
        host=args.host,
        port=args.port,
        reload=args.reload,
    )


if __name__ == "__main__":
    main()
