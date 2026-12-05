variable "project_id" {
  description = "GCP project that hosts Chess Wrapped."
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
  description = "Days before objects in the wrapped bucket (stats JSON, later MP4s) are deleted."
  type        = number
  default     = 30
}
