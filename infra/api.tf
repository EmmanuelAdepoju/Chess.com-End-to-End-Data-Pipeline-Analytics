# ---------------------------------------------------------------- Wrapped API (Cloud Run)

resource "google_cloud_run_v2_service" "api" {
  name                = "wrapped-api"
  location            = var.region
  ingress             = "INGRESS_TRAFFIC_ALL"
  deletion_protection = false

  template {
    service_account = google_service_account.sa["api"].email
    timeout         = "120s" # a cold Wrapped build is ~10-30 s, mostly waiting on Chess.com

    # Chess.com calls are serial per instance, so keep instances small and let
    # Cloud Run scale out. max_instance_count also caps cost and Chess.com load.
    max_instance_request_concurrency = 4
    scaling {
      min_instance_count = 0
      max_instance_count = var.api_max_instances
    }

    containers {
      image = var.api_image

      resources {
        limits = {
          cpu    = var.api_cpu
          memory = "1Gi" # peak measured < 300 MB
        }
        cpu_idle          = true # billed only while handling requests
        startup_cpu_boost = true
      }

      env {
        name  = "BACKEND"
        value = "firestore"
      }
      env {
        name  = "GOLD_BUCKET"
        value = google_storage_bucket.gold.name
      }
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
        name  = "TASKS_QUEUE"
        value = google_cloud_tasks_queue.backfill.id
      }
      env {
        name  = "WORKER_URL"
        value = google_cloud_run_v2_service.worker.uri
      }
      env {
        name  = "TASKS_INVOKER_SA"
        value = google_service_account.tasks.email
      }
      env {
        name  = "RENDER_QUEUE"
        value = google_cloud_tasks_queue.render.id
      }
      env {
        name  = "RENDER_URL"
        value = google_cloud_run_v2_service.render.uri
      }
      env {
        name  = "VIDEO_BUCKET"
        value = google_storage_bucket.wrapped.name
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
      env {
        name  = "GOOGLE_CLOUD_PROJECT"
        value = var.project_id
      }
      dynamic "env" {
        for_each = var.chesscom_contact == "" ? [] : [var.chesscom_contact]
        content {
          name  = "CHESSCOM_CONTACT"
          value = env.value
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
    # GitHub Actions deploys new images; Terraform owns everything else.
    ignore_changes = [template[0].containers[0].image, client, client_version]
  }

  depends_on = [google_project_service.apis, google_secret_manager_secret_iam_member.resend_reader]
}

# Public: the site (Firebase Hosting rewrite) calls it without auth.
resource "google_cloud_run_v2_service_iam_member" "api_public" {
  name     = google_cloud_run_v2_service.api.name
  location = google_cloud_run_v2_service.api.location
  role     = "roles/run.invoker"
  member   = "allUsers"
}

# ---------------------------------------------------------------- Deploys from GitHub Actions (keyless)

resource "google_iam_workload_identity_pool" "github" {
  workload_identity_pool_id = "github"
  display_name              = "GitHub Actions"

  depends_on = [google_project_service.apis]
}

resource "google_iam_workload_identity_pool_provider" "github" {
  workload_identity_pool_id          = google_iam_workload_identity_pool.github.workload_identity_pool_id
  workload_identity_pool_provider_id = "chess-wrapped"
  display_name                       = "chess-wrapped repo"

  attribute_mapping = {
    "google.subject"          = "assertion.sub"
    "attribute.repository_id" = "assertion.repository_id"
    "attribute.ref"           = "assertion.ref"
  }
  # Only pushes to main of this repo (matched by numeric ID, which survives renames).
  attribute_condition = "assertion.repository_id == '${var.github_repository_id}' && assertion.ref == 'refs/heads/main'"

  oidc {
    issuer_uri = "https://token.actions.githubusercontent.com"
  }
}

resource "google_service_account" "deployer" {
  account_id   = "cw-deployer"
  display_name = "chess-wrapped: GitHub Actions deployer"

  depends_on = [google_project_service.apis]
}

resource "google_service_account_iam_member" "deployer_wif" {
  service_account_id = google_service_account.deployer.name
  role               = "roles/iam.workloadIdentityUser"
  member             = "principalSet://iam.googleapis.com/${google_iam_workload_identity_pool.github.name}/attribute.repository_id/${var.github_repository_id}"
}

resource "google_artifact_registry_repository_iam_member" "deployer_push" {
  location   = google_artifact_registry_repository.images.location
  repository = google_artifact_registry_repository.images.name
  role       = "roles/artifactregistry.writer"
  member     = google_service_account.deployer.member
}

resource "google_cloud_run_v2_service_iam_member" "deployer_run" {
  name     = google_cloud_run_v2_service.api.name
  location = google_cloud_run_v2_service.api.location
  role     = "roles/run.developer"
  member   = google_service_account.deployer.member
}

# Deploying a revision that runs as cw-api requires actAs on cw-api.
resource "google_service_account_iam_member" "deployer_acts_as_api" {
  service_account_id = google_service_account.sa["api"].name
  role               = "roles/iam.serviceAccountUser"
  member             = google_service_account.deployer.member
}
