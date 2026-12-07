output "artifact_registry" {
  value = "${var.region}-docker.pkg.dev/${var.project_id}/${google_artifact_registry_repository.images.repository_id}"
}

output "gold_bucket" {
  value = google_storage_bucket.gold.url
}

output "wrapped_bucket" {
  value = google_storage_bucket.wrapped.url
}

output "service_accounts" {
  value = { for k, sa in google_service_account.sa : k => sa.email }
}

output "api_url" {
  value = google_cloud_run_v2_service.api.uri
}

output "github_wif_provider" {
  description = "workload_identity_provider for google-github-actions/auth"
  value       = google_iam_workload_identity_pool_provider.github.name
}

output "github_deployer_sa" {
  value = google_service_account.deployer.email
}

output "worker_url" {
  value = google_cloud_run_v2_service.worker.uri
}

output "site_url" {
  value = google_firebase_hosting_site.web.default_url
}

output "render_url" {
  value = google_cloud_run_v2_service.render.uri
}
