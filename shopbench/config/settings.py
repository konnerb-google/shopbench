"""Centralized configuration and secret resolution for ShopBench.

Supports three credential modes out of the box:
1. Local `.env` / environment variables (`GEMINI_API_KEY`).
2. Google Cloud Vertex AI via Application Default Credentials (`GOOGLE_GENAI_USE_VERTEXAI=TRUE`).
3. Google Cloud Secret Manager (`USE_SECRET_MANAGER=true` + `GCP_PROJECT_ID`).
"""

from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CATALOG_PATH = Path(__file__).resolve().parents[1] / "data" / "hardware_catalog.json"


class ShopBenchSettings(BaseSettings):
    """Validated runtime settings for ShopBench agents, tools, memory, and telemetry."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # Application identity
    app_name: str = Field(
        default="shopbench",
        description="ADK application name matching the root package directory.",
    )
    environment: str = Field(
        default="development",
        alias="SHOPBENCH_ENV",
        description="Runtime environment label (development, test, production).",
    )

    # Strategic Model Routing Tiers (Pillar 3, Criterion 10)
    fast_model: str = Field(
        default="gemini-2.5-flash",
        alias="SHOPBENCH_FAST_MODEL",
        description="Low-latency, cost-efficient model for routing, parallel scouts, presenter, and async memory.",
    )
    reasoning_model: str = Field(
        default="gemini-2.5-pro",
        alias="SHOPBENCH_REASONING_MODEL",
        description="Deep multi-constraint reasoning model for build synthesis and safety/feasibility critique.",
    )

    # Credential & Platform Settings (Pillar 5, Criterion 19)
    gemini_api_key: str | None = Field(
        default=None,
        alias="GEMINI_API_KEY",
        description="Optional Gemini API key for Google AI Studio mode.",
    )
    use_vertexai: bool = Field(
        default=False,
        alias="GOOGLE_GENAI_USE_VERTEXAI",
        description="When True, uses Vertex AI via Application Default Credentials (ADC).",
    )
    google_cloud_project: str | None = Field(
        default=None,
        alias="GOOGLE_CLOUD_PROJECT",
        description="Google Cloud project ID for Vertex AI, Secret Manager, and Cloud Trace.",
    )
    google_cloud_location: str = Field(
        default="us-central1",
        alias="GOOGLE_CLOUD_LOCATION",
        description="Google Cloud region for Vertex AI and Model Armor.",
    )
    use_secret_manager: bool = Field(
        default=False,
        alias="USE_SECRET_MANAGER",
        description="When True, fetches GEMINI_API_KEY from Google Cloud Secret Manager if not already set.",
    )
    gcp_project_id: str | None = Field(
        default=None,
        alias="GCP_PROJECT_ID",
        description="Explicit GCP project ID for Secret Manager lookup (falls back to GOOGLE_CLOUD_PROJECT).",
    )
    gemini_api_key_secret_id: str = Field(
        default="shopbench-gemini-api-key",
        alias="GEMINI_API_KEY_SECRET_ID",
        description="Secret Manager secret ID storing the Gemini API key.",
    )
    gemini_api_key_secret_version: str = Field(
        default="latest",
        alias="GEMINI_API_KEY_SECRET_VERSION",
        description="Secret Manager version string.",
    )

    # Persistent Session & Async Memory Paths (Pillar 2, Criteria 7 & 8)
    session_db_url: str = Field(
        default="sqlite+aiosqlite:///./data/shopbench_sessions.db",
        alias="SESSION_DB_URL",
        description="SQLAlchemy async URL for ADK DatabaseSessionService.",
    )
    memory_db_path: str = Field(
        default="./data/shopbench_maker_memory.db",
        alias="MEMORY_DB_PATH",
        description="SQLite file path for durable cross-session maker workshop profiles.",
    )

    # History Compaction Settings (Pillar 2, Criterion 6)
    compaction_interval: int = Field(
        default=4,
        ge=1,
        le=50,
        alias="COMPACTION_INTERVAL",
        description="Number of turns between automatic ADK conversation history compactions.",
    )
    compaction_overlap_size: int = Field(
        default=1,
        ge=0,
        le=10,
        alias="COMPACTION_OVERLAP_SIZE",
        description="Number of recent overlapping invocations retained verbatim across compactions.",
    )

    # Local MCP Hardware Catalog Integration (Pillar 1, Criterion 2)
    use_mcp_catalog: bool = Field(
        default=True,
        alias="USE_MCP_CATALOG",
        description="When True, connects lumber_and_catalog_scout_agent to the local stdio MCP server via McpToolset.",
    )
    catalog_data_path: str = Field(
        default=str(DEFAULT_CATALOG_PATH),
        alias="CATALOG_DATA_PATH",
        description="Path to the curated hardware and lumber catalog JSON file.",
    )

    # Guardrails & Safety Policy Thresholds (Pillar 3, Criterion 11)
    max_pickup_cart_usd: float = Field(
        default=1500.0,
        gt=0.0,
        le=25000.0,
        alias="MAX_PICKUP_CART_USD",
        description="Maximum single-order USD subtotal allowed for hardware pickup reservations.",
    )
    min_structural_safety_factor: float = Field(
        default=2.0,
        ge=1.5,
        le=10.0,
        alias="MIN_STRUCTURAL_SAFETY_FACTOR",
        description="Minimum required structural load safety factor across shelves, racks, and furniture.",
    )
    model_armor_template: str | None = Field(
        default=None,
        alias="MODEL_ARMOR_TEMPLATE",
        description="Optional Vertex AI Model Armor template resource path for enterprise prompt screening.",
    )

    # Observability & Distributed Tracing (Pillar 4, Criteria 13 & 15)
    log_level: str = Field(
        default="INFO",
        alias="LOG_LEVEL",
        description="Minimum log severity emitted by structured JSON logger.",
    )
    enable_cloud_trace: bool = Field(
        default=False,
        alias="ENABLE_CLOUD_TRACE",
        description="When True, attaches Cloud Trace exporter to OpenTelemetry TracerProvider.",
    )
    otel_exporter_otlp_endpoint: str | None = Field(
        default=None,
        alias="OTEL_EXPORTER_OTLP_ENDPOINT",
        description="Optional OTLP HTTP collector endpoint for trace export.",
    )

    def resolved_gcp_project(self) -> str | None:
        """Return whichever GCP project identifier is configured."""
        return self.gcp_project_id or self.google_cloud_project

    def resolved_memory_db_path(self) -> Path:
        """Return an absolute writable path for the SQLite maker memory database."""
        candidate = Path(self.memory_db_path)
        if not candidate.is_absolute():
            candidate = PROJECT_ROOT / candidate
        try:
            candidate.parent.mkdir(parents=True, exist_ok=True)
            return candidate
        except OSError:
            fallback = Path("/tmp/shopbench/data") / candidate.name
            fallback.parent.mkdir(parents=True, exist_ok=True)
            return fallback

    def resolved_session_db_url(self) -> str:
        """Return a SQLAlchemy URL whose local SQLite file directory is writable."""
        url = self.session_db_url
        if not url.startswith("sqlite") or ":memory:" in url:
            return url
        prefix, sep, raw_path = url.partition(":///")
        if not sep or not raw_path:
            return url
        path_obj = Path(raw_path)
        if not path_obj.is_absolute():
            path_obj = PROJECT_ROOT / path_obj
        try:
            path_obj.parent.mkdir(parents=True, exist_ok=True)
            return f"{prefix}:///{path_obj}"
        except OSError:
            fallback = Path("/tmp/shopbench/data") / path_obj.name
            fallback.parent.mkdir(parents=True, exist_ok=True)
            return f"{prefix}:///{fallback}"

    def ensure_data_directories(self) -> None:
        """Ensure parent directories for SQLite session and memory stores exist."""
        self.memory_db_path = str(self.resolved_memory_db_path())
        self.session_db_url = self.resolved_session_db_url()

    def resolve_runtime_secrets(self) -> str | None:
        """Resolve Gemini API key from env or Secret Manager when enabled.

        Never logs secret values. Populates `GEMINI_API_KEY` in `os.environ`
        only if fetched from Secret Manager so `google-genai` clients pick it up.
        """
        if self.use_vertexai:
            os.environ["GOOGLE_GENAI_USE_VERTEXAI"] = "TRUE"
            if self.resolved_gcp_project():
                os.environ.setdefault("GOOGLE_CLOUD_PROJECT", self.resolved_gcp_project() or "")
            os.environ.setdefault("GOOGLE_CLOUD_LOCATION", self.google_cloud_location)
            return None

        if self.gemini_api_key and self.gemini_api_key != "your-gemini-api-key-placeholder":
            os.environ.setdefault("GEMINI_API_KEY", self.gemini_api_key)
            return self.gemini_api_key

        if self.use_secret_manager:
            project_id = self.resolved_gcp_project()
            if not project_id:
                raise ValueError(
                    "USE_SECRET_MANAGER=true requires GCP_PROJECT_ID or GOOGLE_CLOUD_PROJECT."
                )
            secret_value = fetch_secret_from_gcp(
                project_id=project_id,
                secret_id=self.gemini_api_key_secret_id,
                version_id=self.gemini_api_key_secret_version,
            )
            if secret_value:
                self.gemini_api_key = secret_value
                os.environ["GEMINI_API_KEY"] = secret_value
                return secret_value

        return self.gemini_api_key


def fetch_secret_from_gcp(
    project_id: str,
    secret_id: str,
    version_id: str = "latest",
) -> str:
    """Fetch a UTF-8 secret payload from Google Cloud Secret Manager.

    Args:
        project_id: Target GCP project ID owning the secret.
        secret_id: Secret Manager secret identifier.
        version_id: Secret version (defaults to 'latest').

    Returns:
        Decoded secret string stripped of trailing newlines.
    """
    from google.cloud import secretmanager

    client = secretmanager.SecretManagerServiceClient()
    secret_name = f"projects/{project_id}/secrets/{secret_id}/versions/{version_id}"
    response = client.access_secret_version(request={"name": secret_name})
    return response.payload.data.decode("utf-8").strip()


@lru_cache(maxsize=1)
def get_settings() -> ShopBenchSettings:
    """Return cached singleton settings and prepare local data directories."""
    settings = ShopBenchSettings()
    settings.ensure_data_directories()
    if settings.use_secret_manager or settings.use_vertexai or settings.gemini_api_key:
        settings.resolve_runtime_secrets()
    return settings


def reset_settings_cache() -> None:
    """Clear cached settings singleton (used in deterministic unit tests)."""
    get_settings.cache_clear()
