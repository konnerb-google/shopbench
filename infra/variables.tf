variable "project_id" {
  description = "Google Cloud Project ID hosting ShopBench."
  type        = string
}

variable "region" {
  description = "Google Cloud region for Cloud Run and Vertex AI."
  type        = string
  default     = "us-central1"
}

variable "service_name" {
  description = "Cloud Run service name."
  type        = string
  default     = "shopbench-concierge"
}

variable "container_image" {
  description = "Artifact Registry container image URI for ShopBench."
  type        = string
}

variable "session_db_url" {
  description = "SQLAlchemy async session database URL (SQLite on mounted volume or Cloud SQL Postgres)."
  type        = string
  default     = "sqlite+aiosqlite:////app/data/shopbench_sessions.db"
}

variable "fast_model" {
  description = "Low-latency Gemini model tier for routing, scouts, and presentation."
  type        = string
  default     = "gemini-2.5-flash"
}

variable "reasoning_model" {
  description = "Complex multi-constraint Gemini model tier for build synthesis and safety critique."
  type        = string
  default     = "gemini-2.5-pro"
}

variable "allow_unauthenticated" {
  description = "Whether to expose the Cloud Run demo URL publicly (false by default for enterprise posture)."
  type        = bool
  default     = false
}
