#!/usr/bin/env bash
# ============================================================================
# ShopBench — Cloud Run Deployment Script (Pillar 5, Criterion 18)
# Supports both `gcloud run deploy` (container build via Dockerfile with
# --session_service_uri, --trace_to_cloud, and Secret Manager bindings) and
# `adk deploy cloud_run` when DEPLOY_METHOD=adk.
# ============================================================================
set -euo pipefail

PROJECT_ID="${GOOGLE_CLOUD_PROJECT:-${GCP_PROJECT_ID:-}}"
REGION="${GOOGLE_CLOUD_LOCATION:-us-central1}"
SERVICE_NAME="${SERVICE_NAME:-shopbench-concierge}"
DEPLOY_METHOD="${DEPLOY_METHOD:-gcloud}"
SESSION_DB_URL="${SESSION_DB_URL:-sqlite+aiosqlite:////app/data/shopbench_sessions.db}"
SECRET_NAME="${GEMINI_API_KEY_SECRET_ID:-shopbench-gemini-api-key}"
SERVICE_ACCOUNT="${RUNTIME_SERVICE_ACCOUNT:-}"

if [[ -z "${PROJECT_ID}" ]]; then
  echo "ERROR: Set GOOGLE_CLOUD_PROJECT (or GCP_PROJECT_ID) before deploying." >&2
  exit 1
fi

echo "==> Deploying ${SERVICE_NAME} to Google Cloud Run (project=${PROJECT_ID}, region=${REGION}, method=${DEPLOY_METHOD})"

if [[ "${DEPLOY_METHOD}" == "adk" ]]; then
  adk deploy cloud_run \
    --project="${PROJECT_ID}" \
    --region="${REGION}" \
    --service_name="${SERVICE_NAME}" \
    --app_name="shopbench" \
    --with_ui \
    --trace_to_cloud \
    --session_service_uri="${SESSION_DB_URL}" \
    ./shopbench
else
  EXTRA_ARGS=()
  if [[ -n "${SERVICE_ACCOUNT}" ]]; then
    EXTRA_ARGS+=("--service-account=${SERVICE_ACCOUNT}")
  fi
  if [[ "${BIND_GEMINI_SECRET:-false}" == "true" ]]; then
    EXTRA_ARGS+=("--set-secrets=GEMINI_API_KEY=${SECRET_NAME}:latest")
  fi

  gcloud run deploy "${SERVICE_NAME}" \
    --project="${PROJECT_ID}" \
    --region="${REGION}" \
    --source="." \
    --port=8080 \
    --memory="2Gi" \
    --cpu="2" \
    --no-allow-unauthenticated \
    --set-env-vars="GOOGLE_GENAI_USE_VERTEXAI=TRUE,GOOGLE_CLOUD_PROJECT=${PROJECT_ID},GOOGLE_CLOUD_LOCATION=${REGION},SESSION_DB_URL=${SESSION_DB_URL},ENABLE_CLOUD_TRACE=true,USE_MCP_CATALOG=true" \
    "${EXTRA_ARGS[@]}"
fi

echo "==> Deployment complete."
