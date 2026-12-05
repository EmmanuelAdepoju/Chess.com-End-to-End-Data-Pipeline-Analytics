terraform {
  required_version = ">= 1.6"

  required_providers {
    google = {
      source  = "hashicorp/google"
      version = "~> 8.0"
    }
  }

  # State lives in a GCS bucket created once by hand (see README.md).
  # Pass it at init time: terraform init -backend-config="bucket=<project>-tfstate"
  backend "gcs" {
    prefix = "chess-wrapped"
  }
}

provider "google" {
  project = var.project_id
  region  = var.region

  # The budget API is billed to a quota project. Without this, gcloud user
  # credentials fall back to whatever project gcloud happens to point at.
  billing_project       = var.project_id
  user_project_override = true
}
