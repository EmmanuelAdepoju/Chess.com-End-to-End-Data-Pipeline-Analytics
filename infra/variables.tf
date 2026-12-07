variable "project_id" {
  description = "GCP project that hosts Chess Wrapped."
  type        = string
}

variable "project_number" {
  description = "Numeric project number, used by the budget filter. Passed in rather than looked up so the first apply doesn't depend on the Resource Manager API already being on."
  type        = string
}

variable "region" {
  description = "Region for Cloud Run, Firestore, buckets and Artifact Registry. us-central1 keeps Cloud Storage inside the Always Free tier (US regions only)."
  type        = string
  default     = "us-central1"
}

variable "billing_account" {
  description = "Billing account ID (XXXXXX-XXXXXX-XXXXXX) the budget is attached to."
  type        = string
}

variable "budget_amount_usd" {
  description = "Monthly budget. Alerts fire at 50%, 90% and 100% of it."
  type        = number
  default     = 10
}

variable "wrapped_retention_days" {
  description = "Days before objects in the wrapped bucket (the videos) are deleted."
  type        = number
  default     = 30
}

variable "api_image" {
  description = "Image for the first deploy of wrapped-api. Later deploys come from GitHub Actions (Terraform ignores image changes)."
  type        = string
}

variable "api_cpu" {
  description = "vCPUs per wrapped-api instance."
  type        = string
  default     = "1"
}

variable "api_max_instances" {
  description = "Upper bound on wrapped-api instances: caps cost and total Chess.com traffic."
  type        = number
  default     = 3
}

variable "chesscom_contact" {
  description = "Contact address sent in the Chess.com User-Agent. Empty sends none."
  type        = string
  default     = ""
}

variable "github_repository_id" {
  description = "Numeric GitHub repo ID allowed to deploy (survives repo renames)."
  type        = string
  default     = "910574203" # EmmanuelAdepoju/Chess.com-End-to-End-Data-Pipeline-Analytics
}

variable "public_base_url" {
  description = "Base URL for links in emails (confirm, unsubscribe). The Cloud Run URL until the site's domain is live."
  type        = string
  default     = "https://wrapped-api-4pwkd3nyfa-uc.a.run.app"
}

variable "app_name" {
  description = "Product name shown in emails and pages (placeholder until the name is decided)."
  type        = string
  default     = "Chess Wrapped"
}

variable "email_from" {
  description = "Sender for emails. Resend's test sender only delivers to the Resend account's own address; switch to a verified domain before launch."
  type        = string
  default     = "Chess Wrapped <onboarding@resend.dev>"
}

variable "hosting_site_id" {
  description = "Firebase Hosting site: the site is served at https://<id>.web.app (ids are global)."
  type        = string
  default     = "chess-wrapped"
}

variable "render_image" {
  description = "Image for the first deploy of wrapped-render. Later deploys come from GitHub Actions."
  type        = string
}

variable "site_origins" {
  description = "Where the site runs: allowed to fetch videos from the -wrapped bucket (CORS)."
  type        = list(string)
  default = [
    "https://chess-wrapped.web.app",
    "https://chess-wrapped.firebaseapp.com",
    "http://localhost:5173",
    "http://localhost:4173",
  ]
}
