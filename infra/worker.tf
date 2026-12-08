# ---------------------------------------------------------------- Private worker: backfills and the weekly email
#
# Backfill: confirming a subscription (API) queues a task; Cloud Tasks calls the
# worker with an OIDC token for cw-tasks; the worker loads the subscriber's
# history into the gold bucket.
# Weekly: Cloud Scheduler calls the worker every hour Fri-Sun UTC, also as
# cw-tasks; each call emails the subscribers whose Saturday 08:00 has passed
# (api/app/weekly.py).
# One instance, one request at a time: Chess.com only ever sees one request.

resource "google_service_account" "tasks" {
  account_id   = "cw-tasks"
  display_name = "chess-wrapped: calls the worker (Cloud Tasks, Scheduler)"

  depends_on = [google_project_service.apis]
}

resource "google_cloud_tasks_queue" "backfill" {
  name     = "backfill"
  location = var.region

  rate_limits {
    max_dispatches_per_second = 1
    max_concurrent_dispatches = 1
  }

  retry_config {
    max_attempts  = 6
    min_backoff   = "60s"
    max_backoff   = "3600s"
    max_doublings = 4
  }

  depends_on = [google_project_service.apis]
}

resource "google_cloud_run_v2_service" "worker" {
  name                = "wrapped-worker"
  location            = var.region
  ingress             = "INGRESS_TRAFFIC_INTERNAL_ONLY" # Cloud Tasks counts as internal
  deletion_protection = false

  template {
    service_account                  = google_service_account.sa["weekly"].email # the subscriber pipeline identity
    timeout                          = "900s"
    max_instance_request_concurrency = 1

    scaling {
      min_instance_count = 0
      max_instance_count = 1
    }

    containers {
      image = var.api_image

      resources {
        limits = {
          cpu    = "1"
          memory = "1Gi"
        }
        cpu_idle          = true
        startup_cpu_boost = true
      }

      env {
        name  = "ROLE"
        value = "worker"
      }
      env {
        name  = "BACKEND"
        value = "firestore"
      }
      env {
        name  = "GOOGLE_CLOUD_PROJECT"
        value = var.project_id
      }
      env {
        name  = "GOLD_BUCKET"
        value = google_storage_bucket.gold.name
      }
      dynamic "env" {
        for_each = var.chesscom_contact == "" ? [] : [var.chesscom_contact]
        content {
          name  = "CHESSCOM_CONTACT"
          value = env.value
        }
      }
      # The weekly email
      env {
        name  = "PUBLIC_BASE_URL"
        value = var.public_base_url
      }
      env {
        name  = "APP_NAME"
        value = var.app_name
      }
      env {
        name  = "EMAIL_FROM"
        value = var.email_from
      }
      env {
        name = "RESEND_API_KEY"
        value_source {
          secret_key_ref {
            secret  = google_secret_manager_secret.resend_api_key.secret_id
            version = "latest"
          }
        }
      }

      startup_probe {
        http_get {
          path = "/api/health"
        }
        period_seconds    = 2
        failure_threshold = 30 # 60 s: a cold start once took 29 s and missed a 30 s window
      }
    }
  }

  lifecycle {
    ignore_changes = [template[0].containers[0].image, client, client_version]
  }

  depends_on = [google_project_service.apis, google_secret_manager_secret_iam_member.resend_reader]
}

# Saturday 08:00 local happens between Fri 18:00 UTC (UTC+14) and Sat 20:00 UTC
# (UTC-12); hourly Fri-Sun covers it with room to catch up after a failed run.
resource "google_cloud_scheduler_job" "weekly" {
  name             = "weekly-report"
  region           = var.region
  description      = "Saturday email: hourly call; the worker sends to whoever is due."
  schedule         = "0 * * * 5,6,0"
  time_zone        = "Etc/UTC"
  attempt_deadline = "900s" # the worker's own time budget is 600 s
  # No retry_config: the default is no retries, and the next hourly call is the retry.

  http_target {
    http_method = "POST"
    uri         = "${google_cloud_run_v2_service.worker.uri}/internal/weekly"

    oidc_token {
      service_account_email = google_service_account.tasks.email
      audience              = google_cloud_run_v2_service.worker.uri
    }
  }

  depends_on = [google_project_service.apis]
}

# Only cw-tasks may call the worker.
resource "google_cloud_run_v2_service_iam_member" "worker_invoker" {
  name     = google_cloud_run_v2_service.worker.name
  location = google_cloud_run_v2_service.worker.location
  role     = "roles/run.invoker"
  member   = google_service_account.tasks.member
}

# The API queues backfills, signing them as cw-tasks.
resource "google_cloud_tasks_queue_iam_member" "api_enqueue" {
  name     = google_cloud_tasks_queue.backfill.name
  location = google_cloud_tasks_queue.backfill.location
  role     = "roles/cloudtasks.enqueuer"
  member   = google_service_account.sa["api"].member
}

resource "google_service_account_iam_member" "api_acts_as_tasks" {
  service_account_id = google_service_account.tasks.name
  role               = "roles/iam.serviceAccountUser"
  member             = google_service_account.sa["api"].member
}

# GitHub Actions deploys the worker too.
resource "google_cloud_run_v2_service_iam_member" "deployer_worker" {
  name     = google_cloud_run_v2_service.worker.name
  location = google_cloud_run_v2_service.worker.location
  role     = "roles/run.developer"
  member   = google_service_account.deployer.member
}

resource "google_service_account_iam_member" "deployer_acts_as_weekly" {
  service_account_id = google_service_account.sa["weekly"].name
  role               = "roles/iam.serviceAccountUser"
  member             = google_service_account.deployer.member
}
