# ---------------------------------------------------------------- MP4 renders: Cloud Tasks -> private render service
#
# "Get the video" on the site: POST /api/video queues a task carrying the
# Wrapped payload; Cloud Tasks calls wrapped-render (Node + Remotion, render/)
# as cw-tasks; it renders the same composition the site plays and uploads the
# MP4 to the -wrapped bucket (deleted after 30 days). The API hands out signed
# links to it.
#
# Cost: a full Wrapped is ~2 min on 4 vCPU, so ~480 vCPU-seconds a render;
# Cloud Run's free 180,000 vCPU-seconds a month cover a few hundred renders.
# The API limits new renders to 3 an hour per IP, and the queue to 2 at once.

resource "google_service_account" "render" {
  account_id   = "cw-render"
  display_name = "chess-wrapped: MP4 render service"

  depends_on = [google_project_service.apis]
}

# The renderer only writes (and checks for) videos; nothing else.
resource "google_storage_bucket_iam_member" "render_videos" {
  bucket = google_storage_bucket.wrapped.name
  role   = "roles/storage.objectUser"
  member = google_service_account.render.member
}

resource "google_cloud_tasks_queue" "render" {
  name     = "render"
  location = var.region

  rate_limits {
    max_dispatches_per_second = 1
    max_concurrent_dispatches = 2 # = max instances: one render per instance
  }

  retry_config {
    max_attempts  = 3
    min_backoff   = "30s"
    max_backoff   = "300s"
    max_doublings = 2
  }

  depends_on = [google_project_service.apis]
}

resource "google_cloud_run_v2_service" "render" {
  name                = "wrapped-render"
  location            = var.region
  ingress             = "INGRESS_TRAFFIC_INTERNAL_ONLY" # Cloud Tasks counts as internal
  deletion_protection = false

  template {
    service_account                  = google_service_account.render.email
    execution_environment            = "EXECUTION_ENVIRONMENT_GEN2" # full Linux for headless Chrome
    timeout                          = "900s"
    max_instance_request_concurrency = 1 # a render uses every core

    scaling {
      min_instance_count = 0
      max_instance_count = 2
    }

    containers {
      image = var.render_image

      resources {
        limits = {
          cpu    = "4"
          memory = "4Gi"
        }
        cpu_idle          = true
        startup_cpu_boost = true
      }

      env {
        name  = "VIDEO_BUCKET"
        value = google_storage_bucket.wrapped.name
      }

      startup_probe {
        http_get {
          path = "/api/health"
        }
        period_seconds    = 2
        failure_threshold = 15
      }
    }
  }

  lifecycle {
    ignore_changes = [template[0].containers[0].image, client, client_version]
  }

  depends_on = [google_project_service.apis]
}

resource "google_cloud_run_v2_service_iam_member" "render_invoker" {
  name     = google_cloud_run_v2_service.render.name
  location = google_cloud_run_v2_service.render.location
  role     = "roles/run.invoker"
  member   = google_service_account.tasks.member
}

# The API queues renders (signed as cw-tasks, already allowed in worker.tf)...
resource "google_cloud_tasks_queue_iam_member" "api_enqueue_render" {
  name     = google_cloud_tasks_queue.render.name
  location = google_cloud_tasks_queue.render.location
  role     = "roles/cloudtasks.enqueuer"
  member   = google_service_account.sa["api"].member
}

# ...and signs download links as itself (IAM signBlob: no key file).
resource "google_service_account_iam_member" "api_signs_urls" {
  service_account_id = google_service_account.sa["api"].name
  role               = "roles/iam.serviceAccountTokenCreator"
  member             = google_service_account.sa["api"].member
}

# GitHub Actions deploys the render service too.
resource "google_cloud_run_v2_service_iam_member" "deployer_render" {
  name     = google_cloud_run_v2_service.render.name
  location = google_cloud_run_v2_service.render.location
  role     = "roles/run.developer"
  member   = google_service_account.deployer.member
}

resource "google_service_account_iam_member" "deployer_acts_as_render" {
  service_account_id = google_service_account.render.name
  role               = "roles/iam.serviceAccountUser"
  member             = google_service_account.deployer.member
}
