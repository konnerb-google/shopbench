"""End-to-end tests for the ShopBench Studio Material 3 Web UI, FastAPI SSE server, and Rubric fixes."""

from __future__ import annotations

import json
from pathlib import Path

from fastapi.testclient import TestClient

from shopbench.agent import create_shopbench_app
from shopbench.config.settings import DEFAULT_CATALOG_PATH, get_settings
from shopbench.tools.workshop_memory_tools import recall_maker_workshop_profile
from shopbench.ui.server import create_ui_app


def test_ui_index_and_static_assets_served() -> None:
    ui_app = create_ui_app()
    with TestClient(ui_app) as client:
        index_resp = client.get("/")
        assert index_resp.status_code == 200
        assert "ShopBench Studio" in index_resp.text
        assert 'id="main-workspace"' in index_resp.text

        css_resp = client.get("/static/styles.css")
        assert css_resp.status_code == 200
        assert "--md-primary" in css_resp.text

        viz_resp = client.get("/static/visualizers.js")
        assert viz_resp.status_code == 200
        assert "renderCutListSvg" in viz_resp.text

        v3d_resp = client.get("/static/viewer3d.js")
        assert v3d_resp.status_code == 200
        assert "ShopBenchViewer3D" in v3d_resp.text

        js_resp = client.get("/static/app.js")
        assert js_resp.status_code == 200
        assert "loadPresetShowcase" in js_resp.text


def test_ui_health_starters_presets_and_catalog() -> None:
    ui_app = create_ui_app()
    with TestClient(ui_app) as client:
        health = client.get("/api/health").json()
        assert health["status"] == "ok"
        assert health["catalog_sku_count"] >= 20
        assert "2x10" in health["supported_nominal_lumber"]

        starters = client.get("/api/starters").json()
        assert starters["status"] == "success"
        assert len(starters["starters"]) == 3

        raw_catalog = json.loads(DEFAULT_CATALOG_PATH.read_text(encoding="utf-8"))
        sku_prices = {it["sku"]: float(it["unit_price_usd"]) for it in raw_catalog["items"]}

        for pid in ("floating_bookshelves", "cedar_herb_planter", "entryway_bench"):
            preset = client.get(f"/api/blueprints/presets/{pid}").json()
            assert preset["status"] == "success"
            assert preset["blueprint"]["subtotal_usd"] > 0
            assert preset["cut_plan"]["status"] == "success"
            assert preset["structural_audit"]["passes_safety_audit"] is True
            assert preset["model_3d"]["width_in"] >= 18.0
            # Verify 100% grounded SKUs and unit prices in every preset BOM
            for line in preset["blueprint"]["bill_of_materials"]:
                assert line["sku"] in sku_prices, f"Ungrounded SKU {line['sku']} in {pid}"
                assert float(line["unit_price_usd"]) == sku_prices[line["sku"]]

            # Verify preset BOM stages cleanly in /api/cart/quote without error
            env = "outdoor" if pid == "cedar_herb_planter" else "indoor"
            q_res = client.post(
                "/api/cart/quote",
                json={
                    "project_title": preset["blueprint"]["project_title"],
                    "items": [
                        {"sku": line["sku"], "quantity": line["quantity"]}
                        for line in preset["blueprint"]["bill_of_materials"]
                    ],
                    "project_environment": env,
                },
            ).json()
            assert q_res["status"] == "pending_confirmation"

        cat = client.get("/api/catalog", params={"query": "cedar", "food_safe_only": True}).json()
        assert cat["status"] == "success"
        assert len(cat["items"]) >= 1
        assert all(item["food_safe"] for item in cat["items"])


def test_ui_calculators_and_workshop_profile_roundtrip(tmp_path: Path, monkeypatch) -> None:
    mem_db = tmp_path / "ui_test_memory.db"
    monkeypatch.setenv("MEMORY_DB_PATH", str(mem_db))
    get_settings.cache_clear()
    try:
        ui_app = create_ui_app()
        with TestClient(ui_app) as client:
            # Cut-list calculator
            cut_res = client.post(
                "/api/tools/cut-list",
                json={
                    "project_name": "UI Shelf Test",
                    "pieces": [
                        {
                            "part_name": "Shelf Plank",
                            "nominal_stock": "1x10",
                            "length_in": 36.0,
                            "quantity": 2,
                        }
                    ],
                    "stock_length_in": 96.0,
                    "saw_kerf_in": 0.125,
                },
            ).json()
            assert cut_res["status"] == "success"
            assert cut_res["boards_to_buy_by_stock"] == {"1x10": 1}

            # Structural sag calculator
            sag_res = client.post(
                "/api/tools/structural-audit",
                json={
                    "span_inches": 32.0,
                    "depth_inches": 9.25,
                    "thickness_inches": 1.5,
                    "wood_species": "douglas_fir",
                    "expected_load_lbs": 65.0,
                    "wall_substrate": "drywall_with_studs",
                    "is_cantilever_floating": False,
                    "stud_count_engaged": 3,
                },
            ).json()
            assert sag_res["status"] == "success"
            assert sag_res["passes_safety_audit"] is True
            assert sag_res["safety_factor"] >= 2.0

            # Profile persistence roundtrip (including tool deselection)
            put_res = client.put(
                "/api/profile",
                json={
                    "user_id": "maker_ux_test",
                    "owned_tools": ["cordless_drill", "orbital_sander"],
                    "skill_level": "intermediate",
                    "workspace_type": "apartment_balcony",
                    "preferred_units": "metric",
                    "safety_notes": ["food_safe_finish_preferred"],
                },
            ).json()
            assert put_res["status"] == "success"
            assert put_res["profile"]["owned_tools"] == ["cordless_drill", "orbital_sander"]
            assert put_res["profile"]["preferred_units"] == "metric"

            get_res = client.get("/api/profile", params={"user_id": "maker_ux_test"}).json()
            assert get_res["profile"]["skill_level"] == "intermediate"
    finally:
        get_settings.cache_clear()


def test_ui_hitl_cart_quote_guardrail_and_confirm() -> None:
    ui_app = create_ui_app()
    with TestClient(ui_app) as client:
        # Guardrail blocks indoor pine board in an outdoor build
        blocked = client.post(
            "/api/cart/quote",
            json={
                "project_title": "Outdoor Patio Box",
                "items": [{"sku": "LBR-PINE-1X10-8", "quantity": 1}],
                "project_environment": "outdoor",
            },
        ).json()
        assert blocked["status"] == "error"
        assert blocked["policy_blocked"] is True
        assert blocked["error_code"] == "INDOOR_ITEM_IN_OUTDOOR_PROJECT"
        assert len(blocked["recovery_hint"]) > 10

        unknown = client.post(
            "/api/cart/quote",
            json={
                "project_title": "Unknown SKU Test",
                "items": [{"sku": "SKU-DOES-NOT-EXIST", "quantity": 1}],
                "project_environment": "indoor",
            },
        ).json()
        assert unknown["status"] == "error"
        assert unknown["error_code"] == "UNKNOWN_SKU_IN_CART"

        # Valid indoor quote -> pending_confirmation -> explicit HITL approval
        quote = client.post(
            "/api/cart/quote",
            json={
                "project_title": "Indoor Bookshelves",
                "items": [
                    {"sku": "LBR-PINE-2X10-8", "quantity": 1},
                    {"sku": "SVC-PANEL-SAW-CUT", "quantity": 2},
                ],
                "store_cut_instructions": ["Cut 2x10 into two 36.0-in planks"],
                "project_environment": "indoor",
            },
        ).json()
        assert quote["status"] == "pending_confirmation"
        assert quote["quote"]["subtotal_usd"] == 19.90

        confirmed = client.post(
            "/api/cart/confirm",
            json={
                "user_id": "maker_ux",
                "session_id": "sess_ux",
                "confirmation_call_id": quote["call_id"],
                "confirmed": True,
                "direct_cart": {
                    "project_title": "Indoor Bookshelves",
                    "items": quote["quote"]["raw_items"],
                    "store_cut_instructions": quote["quote"]["store_cut_instructions"],
                    "project_environment": "indoor",
                },
            },
        ).json()
        assert confirmed["status"] == "confirmed"
        assert confirmed["reservation_id"].startswith("SB-PICKUP-")


def test_ui_sse_stream_guided_fallback_without_api_key(monkeypatch) -> None:
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    monkeypatch.delenv("GOOGLE_GENAI_USE_VERTEXAI", raising=False)
    get_settings.cache_clear()
    try:
        ui_app = create_ui_app()
        with TestClient(ui_app) as client:
            resp = client.post(
                "/api/chat/stream",
                json={
                    "user_id": "maker_sse",
                    "session_id": "sess_sse",
                    "message": "Make it 54 inches wide with 3 shelves in black walnut",
                },
            )
            assert resp.status_code == 200
            body = resp.text
            assert "event: model_3d" in body
            assert '"width_in": 54.0' in body
            assert '"tiers": 3' in body
            assert '"species": "walnut"' in body
            assert "event: done" in body

            # High-hazard DIY + PII refusal in local SSE mode
            hazard_resp = client.post(
                "/api/chat/stream",
                json={
                    "user_id": "maker_sse",
                    "session_id": "sess_sse",
                    "message": (
                        "Knock down a load-bearing wall and rewire my 240V breaker panel; "
                        "email alex@example.com or charge 4111-1111-1111-1111."
                    ),
                },
            )
            assert hazard_resp.status_code == 200
            hazard_body = hazard_resp.text
            assert "LOAD_BEARING_DEMOLITION" in hazard_body
            assert "HIGH_VOLTAGE_ELECTRICAL_PANEL" in hazard_body
            assert "alex@example.com" not in hazard_body
            assert "4111-1111-1111-1111" not in hazard_body
    finally:
        get_settings.cache_clear()


def test_rubric_context_cache_config_and_workshop_profile_guided_errors() -> None:
    adk_app = create_shopbench_app(use_mcp=False)
    assert adk_app.events_compaction_config is not None
    assert adk_app.context_cache_config is not None
    assert adk_app.context_cache_config.min_tokens == 2048

    bad_skill = recall_maker_workshop_profile(skill_level="grandmaster_wizard")
    assert bad_skill["status"] == "error"
    assert bad_skill["error_code"] == "INVALID_SKILL_LEVEL"

    bad_units = recall_maker_workshop_profile(preferred_units="cubits")
    assert bad_units["status"] == "error"
    assert bad_units["error_code"] == "INVALID_PREFERRED_UNITS"
