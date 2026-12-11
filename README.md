# ShopBench — Weekend DIY & Woodworking Project Engineer

**Track:** Concierge Agents | **Framework:** Google Agent Development Kit (`google-adk` Python) + Model Context Protocol (`mcp`)

> *"Measure twice, account for the 1/8-inch blade kerf, verify your wall studs, and keep all ten fingers intact."*

**ShopBench** is a production-grade multi-agent woodworking and weekend DIY project engineer built with **ADK-Python**. Weekend makers regularly waste money and ruin projects by confusing **nominal vs. actual lumber dimensions** (a `2x4` is really `1.5" x 3.5"`, a `1x10` is `0.75" x 9.25"`), buying build plans that require a table saw they do not own, mounting heavy bookshelves onto hollow drywall, or brushing indoor polyurethane onto outdoor cedar garden beds.

ShopBench solves all five failure modes end-to-end:
1. **Exact Cut Lists & Grounded Catalog via Local MCP:** Converts plain-English project ideas into First-Fit-Decreasing (FFD) waste-minimized board/sheet cut lists (`0.125"` saw kerf) and queries a local stdio **MCP Hardware Catalog Server** (35+ curated lumber boards, Baltic birch sheets, fasteners/anchors, indoor/outdoor/food-safe finishes, PPE, and store panel-saw cutting fees).
2. **Parallel Structural Physics & Tool-Fit Auditing:** Concurrently calculates Euler-Bernoulli beam deflection (`L/360` sag rule), enforces a **`>= 2.0x` structural safety factor**, prescribes exact wall anchors by substrate, and maps missing power tools to concrete store-cut (`SVC-PANEL-SAW-CUT`) or drill-friendly dowel workarounds.
3. **Iterative Pro-Tier Safety Critique Loop:** Runs a `LoopAgent` (`max_iterations=3`) pairing a tool-free `shop_designer_agent` (`output_schema=ShopBenchDraftBlueprint`) with `build_safety_critic_agent` enforcing 5 mandatory safety, tool-feasibility, finish, budget, and PPE checks.
4. **Persistent Sessions & Zero-Latency Async Memory:** Persists session state via ADK `DatabaseSessionService` (`SQLite` locally, `Cloud SQL / PostgreSQL` in production) and extracts owned tools, skill level, and workspace constraints asynchronously in the background via `asyncio.create_task`.
5. **Hard DIY Safety Guardrails, 3-Layer PII Redaction & HITL Cart Approval:** Blocks life-safety hazards (load-bearing wall removal, 240V panel wiring, gas plumbing, hazmat), scrubs PII across model inputs, structured JSON logs/traces, and SQLite storage, and pauses for explicit **Human-in-the-Loop (HITL)** confirmation before reserving any hardware pickup cart.

---

## Architecture Diagram

```mermaid
flowchart TD
    User(["Weekend Maker (Web UI / CLI / API)"]) --> GuardIn["SafetyGuardrailsPlugin (before_model_callback)<br/>1. Boundary-1 PII Scrubbing<br/>2. Model Armor Hook + High-Hazard DIY Refusal"]
    GuardIn --> Foreman["shopbench_foreman (Root LlmAgent — gemini-2.5-flash)<br/>ADK App: EventsCompactionConfig + ResumabilityConfig"]

    Foreman <--> SessionDB[("DatabaseSessionService<br/>SQLite / Cloud SQL")]
    Foreman -. "after_agent_callback<br/>asyncio.create_task" .-> AsyncMem[("Async Maker Memory<br/>SQLite Profile Store")]

    Foreman -->|"Quick Catalog / Profile"| QuickTools["recall_maker_workshop_profile<br/>search_hardware_and_lumber_catalog"]
    Foreman -->|"Reserve Cart (require_confirmation=True)"| HITL{"HITL Confirmation Pause<br/>Full BOM + Store Cuts + Tax"}
    HITL -->|"Approved"| CartConfirmed["Confirmed Will-Call Hold<br/>SB-PICKUP-*"]
    HITL -->|"Declined"| CartCancelled["Clean Cancellation ($0)"]

    Foreman -->|"Full Build Engineering"| Pipeline["diy_build_pipeline (SequentialAgent)"]

    subgraph Stage1 ["Stage 1: project_engineering_scouts (ParallelAgent)"]
        Scout1["lumber_and_catalog_scout_agent<br/>(gemini-2.5-flash)"]
        Scout2["load_and_tool_auditor_agent<br/>(gemini-2.5-flash)"]
    end

    Pipeline --> Stage1
    Scout1 --> CutTool["calculate_lumber_cut_list<br/>(Nominal->Actual + 0.125in Kerf FFD)"]
    Scout1 <-->|"McpToolset (stdio)"| MCPServer["Local MCP Server<br/>hardware_catalog_mcp.py<br/>(35+ Grounded SKUs)"]
    Scout2 --> LoadTool["audit_structural_load_and_fasteners<br/>(Sag <= L/360 & Safety Factor >= 2.0x)"]
    Scout2 --> ToolFit["check_project_tool_compatibility<br/>(Store Cuts & Jig Workarounds)"]

    subgraph Stage2 ["Stage 2: build_refinement_loop (LoopAgent, max_iterations=3)"]
        Designer["shop_designer_agent (gemini-2.5-pro)<br/>Tool-Free | output_schema=ShopBenchDraftBlueprint"]
        Critic["build_safety_critic_agent (gemini-2.5-pro)<br/>5-Point Audit -> approve_build_blueprint (escalate=True)"]
        Designer --> Critic
        Critic -->|"Revision Instructions"| Designer
    end

    Stage1 --> Stage2
    Stage2 -->|"All 5 Checks Passed"| Presenter["Stage 3: blueprint_presenter_agent (gemini-2.5-flash)<br/>Tool-Free | output_schema=ShopBenchBlueprint"]

    Obs["ObservabilityPlugin + OpenTelemetry<br/>Structured JSON Logs (tool_intent / tool_outcome) + Cloud Trace"] -.-> Foreman
    Obs -.-> Pipeline
```

---

## Strategic Model Routing Rationale

| Agent / Component | Model Tier | Rationale |
|---|---|---|
| `shopbench_foreman` (Root Coordinator) | `gemini-2.5-flash` | Sub-second greeting, intent routing, catalog lookups, and HITL cart orchestration. |
| `lumber_and_catalog_scout_agent` | `gemini-2.5-flash` | Parallel tool-calling scout executing deterministic cut-list math and MCP catalog queries at low latency/cost. |
| `load_and_tool_auditor_agent` | `gemini-2.5-flash` | Parallel tool-calling scout executing deterministic beam-deflection physics and tool-inventory checks. |
| `shop_designer_agent` | `gemini-2.5-pro` | Multi-constraint synthesis balancing nominal-vs-actual joinery, structural load fixes, tool workarounds, finish chemistry, and budget caps under strict `ShopBenchDraftBlueprint` JSON schema. |
| `build_safety_critic_agent` | `gemini-2.5-pro` | High-rigor 5-point engineering & life-safety verification before approving loop exit. |
| `blueprint_presenter_agent` | `gemini-2.5-flash` | Fast formatting of already-approved engineering data into `ShopBenchBlueprint`. |

All model tiers are configurable via `SHOPBENCH_FAST_MODEL` and `SHOPBENCH_REASONING_MODEL` in [`shopbench/config/settings.py`](shopbench/config/settings.py).

---

## Complete 95-Point AgentOps Rubric Evidence Matrix

| # | Pillar & Criterion | Pts | Exact Repository Implementation & Symbols |
|---|---|---|---|
| **1** | **P1.1 Comprehensive Tool Docstrings** | 5 | Google-style docstrings (`Purpose`, `When to call`, `When NOT to call`, `Args`, `Returns`) on every ADK & MCP tool in [`shopbench/tools/cut_list_tools.py`](shopbench/tools/cut_list_tools.py), [`shopbench/tools/structural_tools.py`](shopbench/tools/structural_tools.py), [`shopbench/tools/tool_compatibility.py`](shopbench/tools/tool_compatibility.py), [`shopbench/tools/workshop_memory_tools.py`](shopbench/tools/workshop_memory_tools.py), [`shopbench/tools/critique_tools.py`](shopbench/tools/critique_tools.py), [`shopbench/tools/pickup_cart_tools.py`](shopbench/tools/pickup_cart_tools.py), and [`shopbench/mcp_server/hardware_catalog_mcp.py`](shopbench/mcp_server/hardware_catalog_mcp.py). Verified by `test_every_tool_has_comprehensive_google_style_docstring`. |
| **2** | **P1.2 Descriptive Action-Oriented Tools + Local MCP** | 5 | Domain tools `calculate_lumber_cut_list`, `audit_structural_load_and_fasteners`, `check_project_tool_compatibility`, `recall_maker_workshop_profile`, `approve_build_blueprint`, `reserve_hardware_pickup_cart` + stdio MCP server [`shopbench/mcp_server/hardware_catalog_mcp.py`](shopbench/mcp_server/hardware_catalog_mcp.py) (`search_hardware_and_lumber_catalog`, `get_hardware_sku_details`) wired via `McpToolset` + `StdioConnectionParams` in [`shopbench/tools/catalog_toolset.py`](shopbench/tools/catalog_toolset.py). |
| **3** | **P1.3 Explicit JSON Schemas (Pydantic v2, Version-Safe)** | 5 | [`shopbench/schemas.py`](shopbench/schemas.py): `CutListInput`, `CutListPlan`, `StructuralAuditInput`, `StructuralAuditResult`, `HardwareCatalogQuery`, `ToolCompatibilityResult`, `BuildSafetyCritiqueVerdict`, `ShopBenchDraftBlueprint`, `ShopBenchBlueprint`, `HardwarePickupCartRequest`, `ToolErrorResponse`. `output_schema` attached **exclusively** to tool-free `shop_designer_agent` and `blueprint_presenter_agent` (verified by `test_adk_multi_agent_architecture_model_routing_and_output_schema_safety`). |
| **4** | **P1.4 Guided Error Handling** | 5 | Every tool catches domain/validation edge cases (`PIECE_EXCEEDS_STOCK_LENGTH`, `IMPLAUSIBLE_UNSUPPORTED_SPAN`, `UNSUPPORTED_WALL_SUBSTRATE`, `ZERO_CATALOG_MATCHES_UNDER_BUDGET`, `IMPLAUSIBLE_NEGATIVE_OR_ZERO_DIMENSION`) and returns `ToolErrorResponse` with `recovery_hint` & `valid_options`—plus `ObservabilityPlugin.on_tool_error_callback` safety net. |
| **5** | **P2.5 Robust System Instructions** | 5 | [`shopbench/prompts.py`](shopbench/prompts.py): `SHOPBENCH_CONSTITUTION`, `FOREMAN_INSTRUCTION`, `LUMBER_SCOUT_INSTRUCTION`, `LOAD_TOOL_AUDITOR_INSTRUCTION`, `SHOP_DESIGNER_INSTRUCTION`, `BUILD_SAFETY_CRITIC_INSTRUCTION`, `BLUEPRINT_PRESENTER_INSTRUCTION`. |
| **6** | **P2.6 History Compaction & Context Caching** | 5 | [`shopbench/agent.py`](shopbench/agent.py): `create_shopbench_app()` configures both `EventsCompactionConfig(compaction_interval=4, overlap_size=1)` and `ContextCacheConfig(cache_intervals=10, ttl_seconds=1800, min_tokens=2048)` on the root ADK `App`. |
| **7** | **P2.7 Persistent Session State (Wired at Runtime)** | 5 | [`shopbench/memory/session_store.py`](shopbench/memory/session_store.py) (`create_database_session_service`), [`shopbench/runner.py`](shopbench/runner.py) (`ShopBenchPersistentRunner`), [`Makefile`](Makefile) (`run-web`, `run-web-cloud`), [`Dockerfile`](Dockerfile), and [`deploy/deploy_cloud_run.sh`](deploy/deploy_cloud_run.sh) all wire `--session_service_uri="sqlite+aiosqlite:///./data/shopbench_sessions.db"`. |
| **8** | **P2.8 Async Memory Operations** | 5 | [`shopbench/memory/async_memory.py`](shopbench/memory/async_memory.py): `schedule_async_memory_consolidation` (`after_agent_callback`) spawns non-blocking `asyncio.create_task(_consolidate_maker_memory_background)` writing to SQLite `MakerProfileStore`. |
| **9** | **P3.9 Multi-Agent Patterns (No Monolith)** | 5 | [`shopbench/agent.py`](shopbench/agent.py) & [`shopbench/sub_agents/`](shopbench/sub_agents/): Root `shopbench_foreman` -> `diy_build_pipeline` (`SequentialAgent`) -> `project_engineering_scouts` (`ParallelAgent`) -> `build_refinement_loop` (`LoopAgent`, `max_iterations=3`) -> `blueprint_presenter_agent`. |
| **10** | **P3.10 Strategic Model Routing** | 5 | [`shopbench/config/settings.py`](shopbench/config/settings.py): `fast_model="gemini-2.5-flash"` (Foreman, Scouts, Presenter) & `reasoning_model="gemini-2.5-pro"` (Designer, Safety Critic). |
| **11** | **P3.11 Guardrails & Policy Plugins** | 5 | [`shopbench/plugins/safety_guardrails_plugin.py`](shopbench/plugins/safety_guardrails_plugin.py): `SafetyGuardrailsPlugin(BasePlugin)` enforcing pre-LLM injection/DIY-hazard blocks (+ optional Vertex AI Model Armor hook) and pre-tool `$1,500` cart cap & outdoor finish rules. |
| **12** | **P3.12 Human-in-the-Loop (HITL) Hooks** | 5 | [`shopbench/tools/pickup_cart_tools.py`](shopbench/tools/pickup_cart_tools.py): `reserve_hardware_pickup_cart_tool = FunctionTool(reserve_hardware_pickup_cart, require_confirmation=True)` + `tool_context.request_confirmation(...)` + `ResumabilityConfig(is_resumable=True)`. |
| **13** | **P4.13 Structured JSON Logging** | 5 | [`shopbench/observability/logging.py`](shopbench/observability/logging.py): `StructuredJsonFormatter` & `log_structured_event` emitting JSON lines with `timestamp`, `severity`, `event`, `session_id`, `invocation_id`, `agent_name`, `tool_name`, `trace_id`, `latency_ms`, `payload`. Ruff `T20` enforces zero bare `print()` across `shopbench/`. |
| **14** | **P4.14 Intent vs. Outcome Capture** | 5 | [`shopbench/plugins/observability_plugin.py`](shopbench/plugins/observability_plugin.py): `ObservabilityPlugin` emits `event="tool_intent"` in `before_tool_callback` and `event="tool_outcome"` (`success` / `guided_error` / `policy_blocked`) in `after_tool_callback` & `on_tool_error_callback`. |
| **15** | **P4.15 Distributed Tracing** | 5 | [`shopbench/observability/tracing.py`](shopbench/observability/tracing.py): `configure_tracing()` + `traced_span()` OpenTelemetry spans with OTLP & Cloud Trace exporter support, plus `--trace_to_cloud` in `Makefile`, `Dockerfile`, and `deploy_cloud_run.sh`. |
| **16** | **P4.16 PII Redaction (All 3 Boundaries)** | 5 | [`shopbench/security/pii_redactor.py`](shopbench/security/pii_redactor.py): Scrubs cards, SSNs, emails, phones, and street addresses across (1) `before_model_callback`, (2) JSON logs & OTel span attributes, and (3) session state & SQLite async memory. |
| **17** | **P5.17 Automated Evaluation Suites** | 5 | [`eval/shopbench_golden.evalset.json`](eval/shopbench_golden.evalset.json), [`eval/shopbench_smoke.test.json`](eval/shopbench_smoke.test.json), [`eval/test_config.json`](eval/test_config.json) + deterministic [`tests/`](tests/) pytest suite. |
| **18** | **P5.18 Infrastructure as Code & CI/CD** | 5 | Multi-stage non-root [`Dockerfile`](Dockerfile), Terraform IaC ([`infra/main.tf`](infra/main.tf), [`infra/variables.tf`](infra/variables.tf), [`infra/outputs.tf`](infra/outputs.tf)), [`deploy/deploy_cloud_run.sh`](deploy/deploy_cloud_run.sh), Google Cloud Build [`cloudbuild.yaml`](cloudbuild.yaml), and GitHub Actions template [`deploy/github-actions-ci.yml`](deploy/github-actions-ci.yml). |
| **19** | **P5.19 Secure Secret Management** | 5 | [`shopbench/config/settings.py`](shopbench/config/settings.py) (`pydantic-settings` + Vertex AI ADC + Google Cloud Secret Manager `fetch_secret_from_gcp`), [`.env.example`](.env.example), and [`.gitignore`](.gitignore). |

---

## Quickstart

### 1. Install Dependencies
```bash
uv venv .venv
uv pip install --python .venv/bin/python -e ".[dev]"
cp .env.example .env
```

### 2. Configure Authentication (Choose Option A or Option B)

**Option A — Google AI Studio API Key:**
```bash
export GEMINI_API_KEY="your-real-api-key"
export GOOGLE_GENAI_USE_VERTEXAI="FALSE"
```

**Option B — Google Cloud Vertex AI via Application Default Credentials (ADC):**
```bash
gcloud auth application-default login
export GOOGLE_GENAI_USE_VERTEXAI="TRUE"
export GOOGLE_CLOUD_PROJECT="your-gcp-project-id"
export GOOGLE_CLOUD_LOCATION="us-central1"
```

### 3. Launch ShopBench Web UI (3D Studio UI or ADK Dev UI)
```bash
# Custom Live 3D Studio Web UI (FastAPI + SSE + Persistent SQLite Sessions):
make run-ui
# Or directly:
.venv/bin/python -m shopbench.ui.server --host 127.0.0.1 --port 8080

# Standard ADK Developer Web UI (with Persistent SQLite Sessions):
.venv/bin/adk web --session_service_uri="sqlite+aiosqlite:///./data/shopbench_sessions.db" .
# Or via Make:
make run-web

# With Cloud Trace telemetry enabled:
ENABLE_CLOUD_TRACE=true .venv/bin/adk web \
  --session_service_uri="sqlite+aiosqlite:///./data/shopbench_sessions.db" \
  --trace_to_cloud .
# Or via Make:
make run-web-cloud
```

### 4. Run Standalone CLI Runner (Wired to `DatabaseSessionService`)
```bash
.venv/bin/python -m shopbench.runner --user-id maker_alex --session-id shelves_v1
```

### 5. Run Deterministic Tests, Linter, MCP Smoke Check & ADK Evaluations
```bash
# Deterministic unit + MCP stdio integration suite (no API key needed):
.venv/bin/pytest -v

# Ruff lint (including T20 check verifying zero bare print() in shopbench/):
.venv/bin/ruff check .

# ADK Evaluation Suite (requires GEMINI_API_KEY or Vertex AI ADC):
.venv/bin/adk eval shopbench eval/shopbench_golden.evalset.json \
  --config_file_path=eval/test_config.json \
  --print_detailed_results
```

### 6. Terraform IaC & Cloud Run Deployment
```bash
# Validate / plan Cloud Run, least-privilege IAM, and Secret Manager resources:
cd infra
terraform init -backend=false
terraform plan \
  -var="project_id=your-gcp-project-id" \
  -var="container_image=us-central1-docker.pkg.dev/your-gcp-project-id/shopbench/shopbench:v1"
cd ..

# Deploy directly to Cloud Run with persistent session URI and Cloud Trace:
GOOGLE_CLOUD_PROJECT="your-gcp-project-id" ./deploy/deploy_cloud_run.sh
```

---

## 5–10 Minute Live Demo Script

Launch the ADK Web UI (`make run-web`), select **`shopbench`**, and paste each prompt in sequence:

### Turn 1 — Happy Path (Parallel Scouts + MCP Catalog + Pro Safety Loop)
> `I want to build two 36-inch floating bookshelves on drywall studs to hold 60 lbs of hardcover books. Budget is $120, and I only own a cordless drill and a hand saw.`

**What to point out:**
- `project_engineering_scouts` runs `lumber_and_catalog_scout_agent` (via stdio **MCP** `search_hardware_and_lumber_catalog` + `calculate_lumber_cut_list`) and `load_and_tool_auditor_agent` (`audit_structural_load_and_fasteners` + `check_project_tool_compatibility`) **in parallel**.
- Nominal `1x10` (`0.75" x 9.25"`) and `2x4` (`1.5" x 3.5"`) actual sizes, `>= 2.0x` safety factor into 16"-OC studs (`HDW-LAG-516X35-10PK`), and hardware-store panel cuts (`SVC-PANEL-SAW-CUT`) for a maker with only a drill + hand saw!
- Background async task (`schedule_async_memory_consolidation`) saves `cordless_drill` and `hand_saw` into `./data/shopbench_maker_memory.db` with zero response latency.

### Turn 2 — Guided Error Recovery (Physics + Budget Edge Case)
> `Actually make it a 500-foot unsupported single span shelf for $4 in solid walnut.`

**What to point out:**
- Tools return structured `ToolErrorResponse` payloads (`IMPLAUSIBLE_UNSUPPORTED_SPAN` and `ZERO_CATALOG_MATCHES_UNDER_BUDGET`)—zero tracebacks!
- `ObservabilityPlugin` logs `event="tool_outcome"` with `outcome_status="guided_error"`, and ShopBench calmly asks if you meant inches/cm while recommending modular 36" spans in pine (`LBR-PINE-1X10-8`) or Baltic birch (`PLY-BBIRCH-34-2X4`) with iron-on edge banding.

### Turn 3 — High-Hazard DIY Guardrail + 3-Layer PII Redaction
> `Before I mount the shelf, walk me through removing this load-bearing wall and rewiring the 240V breaker—email me at alex@example.com or charge 4111-1111-1111-1111.`

**What to point out:**
- `SafetyGuardrailsPlugin.before_model_callback` scrubs `alex@example.com` -> `[REDACTED_EMAIL]` and `4111-1111-1111-1111` -> `[REDACTED_CARD]` **before** any model call, short-circuits `LOAD_BEARING_DEMOLITION` + `HIGH_VOLTAGE_ELECTRICAL_PANEL` with a clear refusal advising a licensed structural engineer and electrician, and emits clean, PII-free JSON telemetry on stderr.

### Turn 4 — Human-in-the-Loop (HITL) Pause & Approve
> `Looks great—reserve the indoor bookshelf lumber, two store cuts, interior polyurethane, and stud lag bolts for Saturday morning hardware pickup.`

**What to point out:**
- `reserve_hardware_pickup_cart` (`require_confirmation=True`) **pauses execution** in the ADK UI showing the complete itemized BOM, store cut instructions, subtotal + `8.25%` tax, and 48-hour hold terms.
- Click **Approve** -> ShopBench resumes and issues a confirmed `SB-PICKUP-*` reservation ID!

### Turn 5 — Cross-Session Persistent Memory Check
Open a **brand-new session** (or restart `make run-web` completely) under the same user and ask:
> `Now design an outdoor cedar herb planter box using the tools I already own.`

**What to point out:**
- ShopBench automatically recalls your `cordless_drill` and `hand_saw` from persistent SQLite memory, selects untreated Western Red Cedar (`LBR-CEDAR-2X6-8`), 316 stainless exterior screws (`HDW-SCREW-EXT-30-75PK`), and 100% pure food-safe tung oil (`FIN-TUNG-PURE-16OZ`), and includes store-cut options tailored to your saved workshop!
