# syntax=docker/dockerfile:1
# ============================================================================
# Stage 1: Builder — resolve & install ShopBench wheels into an isolated venv
# ============================================================================
FROM python:3.12-slim AS builder

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /build

RUN pip install --no-cache-dir uv

COPY pyproject.toml README.md ./
COPY shopbench ./shopbench

RUN uv venv /opt/venv && \
    uv pip install --python /opt/venv/bin/python --no-cache ".[cloud]"

# ============================================================================
# Stage 2: Runtime — minimal non-root production image for Google Cloud Run
# ============================================================================
FROM python:3.12-slim AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PATH="/opt/venv/bin:$PATH" \
    PORT="8080" \
    SESSION_DB_URL="sqlite+aiosqlite:////app/data/shopbench_sessions.db" \
    MEMORY_DB_PATH="/app/data/shopbench_maker_memory.db" \
    ENABLE_CLOUD_TRACE="true" \
    USE_MCP_CATALOG="true"

RUN groupadd --gid 10001 shopbench && \
    useradd --uid 10001 --gid shopbench --create-home --shell /usr/sbin/nologin shopbench

WORKDIR /app

COPY --from=builder /opt/venv /opt/venv
COPY --chown=shopbench:shopbench shopbench ./shopbench
COPY --chown=shopbench:shopbench eval ./eval
COPY --chown=shopbench:shopbench README.md pyproject.toml ./

RUN mkdir -p /app/data && chown -R shopbench:shopbench /app/data

USER shopbench

EXPOSE 8080

# Launches ADK Web/API server or ShopBench 3D Studio UI (when SERVE_MODE=studio)
# wired to persistent DatabaseSessionService and Cloud Trace.
CMD ["sh", "-c", "if [ \"${SERVE_MODE:-web}\" = \"studio\" ]; then exec python -m shopbench.ui.server --host 0.0.0.0 --port ${PORT:-8080}; elif [ \"${ENABLE_CLOUD_TRACE}\" = \"true\" ]; then exec adk ${SERVE_MODE:-web} --host 0.0.0.0 --port ${PORT:-8080} --session_service_uri=\"${SESSION_DB_URL}\" --trace_to_cloud /app; else exec adk ${SERVE_MODE:-web} --host 0.0.0.0 --port ${PORT:-8080} --session_service_uri=\"${SESSION_DB_URL}\" /app; fi"]
