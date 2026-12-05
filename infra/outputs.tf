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
