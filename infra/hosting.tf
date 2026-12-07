# ---------------------------------------------------------------- The site: Firebase Hosting
#
# Firebase Hosting serves web/dist and rewrites /api/** to the wrapped-api
# Cloud Run service (firebase.json), so the browser talks to one origin: no
# CORS. Free tier: 10 GB storage, 360 MB/day transfer.
# Deploy: npm run build && firebase deploy --only hosting (see web/README.md).

resource "google_project_service" "firebase" {
  for_each = toset(["firebase.googleapis.com", "firebasehosting.googleapis.com"])

  service            = each.value
  disable_on_destroy = false
}

# Turns the GCP project into a Firebase project too (nothing else changes).
resource "google_firebase_project" "this" {
  provider = google-beta
  project  = var.project_id

  depends_on = [google_project_service.firebase]
}

resource "google_firebase_hosting_site" "web" {
  provider = google-beta
  project  = var.project_id
  site_id  = var.hosting_site_id

  depends_on = [google_firebase_project.this]
}

# GitHub Actions deploys the site (.github/workflows/deploy-web.yml). Hosting
# has no per-site IAM, so this is project-wide; the project has one site of ours.
resource "google_project_iam_member" "deployer_hosting" {
  project = var.project_id
  role    = "roles/firebasehosting.admin"
  member  = google_service_account.deployer.member
}
