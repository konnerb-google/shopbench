output "cloud_run_service_url" {
  description = "HTTPS endpoint URL of the deployed ShopBench Cloud Run service."
  value       = google_cloud_run_v2_service.shopbench.uri
}

output "runtime_service_account_email" {
  description = "Least-privilege service account attached to the Cloud Run service."
  value       = google_service_account.shopbench_runtime.email
}

output "secret_manager_secret_id" {
  description = "Secret Manager resource ID for ShopBench API credentials."
  value       = google_secret_manager_secret.gemini_api_key.id
}
