locals {
  apis = [
    "artifactregistry.googleapis.com",
    "billingbudgets.googleapis.com",
    "cloudresourcemanager.googleapis.com", # project IAM bindings
    "cloudscheduler.googleapis.com",
    "cloudtasks.googleapis.com",
    "firestore.googleapis.com",
    "iam.googleapis.com",
    "iamcredentials.googleapis.com", # GitHub Actions: workload identity federation
    "run.googleapis.com",
    "secretmanager.googleapis.com",
    "storage.googleapis.com",
    "sts.googleapis.com", # GitHub Actions: workload identity federation
  ]

  # One identity per workload; each gets only the roles it needs below.
  service_accounts = {
    api    = "Wrapped API (Cloud Run service)"
    weekly = "Backfills and weekly report (worker)"
  }
}

# ---------------------------------------------------------------- APIs

resource "google_project_service" "apis" {
  for_each = toset(local.apis)

  service            = each.value
  disable_on_destroy = false # the project is shared; never switch APIs off
}

# ---------------------------------------------------------------- Budget

resource "google_billing_budget" "monthly" {
  billing_account = var.billing_account
  display_name    = "chess-wrapped monthly"

  budget_filter {
    projects = ["projects/${var.project_number}"]
  }

  amount {
    specified_amount {
      currency_code = "USD"
      units         = tostring(var.budget_amount_usd)
    }
  }

  threshold_rules { threshold_percent = 0.5 }
  threshold_rules { threshold_percent = 0.9 }
  threshold_rules { threshold_percent = 1.0 }

  depends_on = [google_project_service.apis]
}

# ---------------------------------------------------------------- Artifact Registry

resource "google_artifact_registry_repository" "images" {
  repository_id = "chess-wrapped"
  location      = var.region
  format        = "DOCKER"
  description   = "Container images for the Wrapped API (and worker) and the render service."

  # Keep storage small (0.5 GB free; the render image alone is ~0.35 GB): the
  # 2 newest versions of each image stay, older ones go after a day.
  cleanup_policies {
    id     = "keep-recent"
    action = "KEEP"
    most_recent_versions {
      keep_count = 2
    }
  }
  cleanup_policies {
    id     = "delete-old"
    action = "DELETE"
    condition {
      older_than = "86400s" # 1 day
    }
  }

  depends_on = [google_project_service.apis]
}

# ---------------------------------------------------------------- Firestore

resource "google_firestore_database" "default" {
  name                    = "(default)" # the free tier applies to the (default) database only
  location_id             = var.region
  type                    = "FIRESTORE_NATIVE"
  delete_protection_state = "DELETE_PROTECTION_ENABLED"
  deletion_policy         = "ABANDON"

  depends_on = [google_project_service.apis]
}

# wrapped_cache/<user>_<year> holds the Wrapped payload as a JSON string.
# Don't index it, and let Firestore delete each doc at its expire_at (written
# as created_at + 30 days by the API).
resource "google_firestore_field" "wrapped_cache_payload" {
  database   = google_firestore_database.default.name
  collection = "wrapped_cache"
  field      = "payload"

  index_config {}
}

# renders/<user>_<year>: what video was queued and when (api/app/video.py).
resource "google_firestore_field" "renders_ttl" {
  database   = google_firestore_database.default.name
  collection = "renders"
  field      = "expire_at"

  ttl_config {}
  index_config {}
}

resource "google_firestore_field" "wrapped_cache_ttl" {
  database   = google_firestore_database.default.name
  collection = "wrapped_cache"
  field      = "expire_at"

  ttl_config {}
  index_config {}
}

# ---------------------------------------------------------------- Buckets

resource "google_storage_bucket" "gold" {
  name                        = "${var.project_id}-gold"
  location                    = var.region
  storage_class               = "STANDARD"
  uniform_bucket_level_access = true
  public_access_prevention    = "enforced"

  versioning {
    enabled = false # partitions are overwritten on purpose
  }

  depends_on = [google_project_service.apis]
}

resource "google_storage_bucket" "wrapped" {
  name                        = "${var.project_id}-wrapped"
  location                    = var.region
  storage_class               = "STANDARD"
  uniform_bucket_level_access = true
  public_access_prevention    = "enforced"

  # Phones fetch the MP4 (signed link) to hand it to the share sheet.
  cors {
    origin          = var.site_origins
    method          = ["GET", "HEAD"]
    response_header = ["Content-Type", "Content-Length", "Content-Disposition"]
    max_age_seconds = 3600
  }

  lifecycle_rule {
    action {
      type = "Delete"
    }
    condition {
      age = var.wrapped_retention_days
    }
  }

  depends_on = [google_project_service.apis]
}

# ---------------------------------------------------------------- Secrets

# The value is added by hand so it never lands in Terraform state:
#   printf '%s' "$RESEND_API_KEY" | gcloud secrets versions add resend-api-key --data-file=-
resource "google_secret_manager_secret" "resend_api_key" {
  secret_id = "resend-api-key"

  replication {
    user_managed {
      replicas {
        location = var.region
      }
    }
  }

  depends_on = [google_project_service.apis]
}

# ---------------------------------------------------------------- Service accounts + IAM

resource "google_service_account" "sa" {
  for_each = local.service_accounts

  account_id   = "cw-${each.key}"
  display_name = "chess-wrapped: ${each.value}"

  depends_on = [google_project_service.apis]
}

# Firestore access can only be granted at project level.
resource "google_project_iam_member" "firestore_user" {
  for_each = google_service_account.sa

  project = var.project_id
  role    = "roles/datastore.user"
  member  = each.value.member
}

# API: writes stats JSON to the wrapped bucket and (for subscriber backfills) gold partitions.
# Weekly job: rewrites gold partitions.
resource "google_storage_bucket_iam_member" "gold_writer" {
  for_each = google_service_account.sa

  bucket = google_storage_bucket.gold.name
  role   = "roles/storage.objectAdmin"
  member = each.value.member
}

resource "google_storage_bucket_iam_member" "wrapped_writer" {
  bucket = google_storage_bucket.wrapped.name
  role   = "roles/storage.objectAdmin"
  member = google_service_account.sa["api"].member
}

# Both send email through Resend.
resource "google_secret_manager_secret_iam_member" "resend_reader" {
  for_each = google_service_account.sa

  secret_id = google_secret_manager_secret.resend_api_key.id
  role      = "roles/secretmanager.secretAccessor"
  member    = each.value.member
}

# Cloud Tasks queue, Scheduler trigger and the Cloud Run services themselves are
# added with the code that needs them (checklist C3 and E1), along with their
# invoker bindings.
