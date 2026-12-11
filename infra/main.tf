terraform {
  required_version = ">= 1.5.0"

  required_providers {
    google = {
      source  = "hashicorp/google"
      version = "~> 5.40"
    }
  }
}

provider "google" {
  project = var.project_id
  region  = var.region
}

# Enable required Google Cloud APIs
resource "google_project_service" "required_apis" {
  for_each = toset([
    "run.googleapis.com",
    "aiplatform.googleapis.com",
    "secretmanager.googleapis.com",
    "cloudtrace.googleapis.com",
    "logging.googleapis.com",
  ])

  project            = var.project_id
  service            = each.value
  disable_on_destroy = false
}

# Dedicated least-privilege runtime Service Account
resource "google_service_account" "shopbench_runtime" {
  account_id   = "${var.service_name}-sa"
  display_name = "ShopBench ADK Cloud Run Runtime Service Account"
  description  = "Least-privilege identity for Vertex AI inference, Cloud Trace, and Secret Manager."
}

# Least-privilege IAM bindings (Vertex AI, Cloud Trace, Cloud Logging)
resource "google_project_iam_member" "vertex_ai_user" {
  project = var.project_id
  role    = "roles/aiplatform.user"
  member  = "serviceAccount:${google_service_account.shopbench_runtime.email}"
}

resource "google_project_iam_member" "cloud_trace_agent" {
  project = var.project_id
  role    = "roles/cloudtrace.agent"
  member  = "serviceAccount:${google_service_account.shopbench_runtime.email}"
}

resource "google_project_iam_member" "log_writer" {
  project = var.project_id
  role    = "roles/logging.logWriter"
  member  = "serviceAccount:${google_service_account.shopbench_runtime.email}"
}

# Secret Manager secret resource for optional Gemini API key / external webhook credentials
resource "google_secret_manager_secret" "gemini_api_key" {
  secret_id = "shopbench-gemini-api-key"

  replication {
    auto {}
  }

  depends_on = [google_project_service.required_apis]
}

resource "google_secret_manager_secret_iam_member" "runtime_secret_accessor" {
  project   = var.project_id
  secret_id = google_secret_manager_secret.gemini_api_key.secret_id
  role      = "roles/secretmanager.secretAccessor"
  member    = "serviceAccount:${google_service_account.shopbench_runtime.email}"
}

# Production Cloud Run v2 Service
resource "google_cloud_run_v2_service" "shopbench" {
  name     = var.service_name
  location = var.region
  ingress  = "INGRESS_TRAFFIC_ALL"

  template {
    service_account = google_service_account.shopbench_runtime.email
    timeout         = "300s"

    scaling {
      min_instance_count = 0
      max_instance_count = 5
    }

    containers {
      image = var.container_image

      ports {
        container_port = 8080
      }

      resources {
        limits = {
          cpu    = "2"
          memory = "2Gi"
        }
      }

      env {
        name  = "GOOGLE_GENAI_USE_VERTEXAI"
        value = "TRUE"
      }
      env {
        name  = "GOOGLE_CLOUD_PROJECT"
        value = var.project_id
      }
      env {
        name  = "GOOGLE_CLOUD_LOCATION"
        value = var.region
      }
      env {
        name  = "SHOPBENCH_FAST_MODEL"
        value = var.fast_model
      }
      env {
        name  = "SHOPBENCH_REASONING_MODEL"
        value = var.reasoning_model
      }
      env {
        name  = "SESSION_DB_URL"
        value = var.session_db_url
      }
      env {
        name  = "ENABLE_CLOUD_TRACE"
        value = "true"
      }
      env {
        name  = "USE_MCP_CATALOG"
        value = "true"
      }
    }
  }

  depends_on = [
    google_project_service.required_apis,
    google_project_iam_member.vertex_ai_user,
    google_project_iam_member.cloud_trace_agent,
  ]
}

resource "google_cloud_run_v2_service_iam_member" "public_invoker" {
  count    = var.allow_unauthenticated ? 1 : 0
  project  = var.project_id
  location = var.region
  name     = google_cloud_run_v2_service.shopbench.name
  role     = "roles/run.invoker"
  member   = "allUsers"
}
