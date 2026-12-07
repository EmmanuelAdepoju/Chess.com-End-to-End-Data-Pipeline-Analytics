terraform {
  required_version = ">= 1.6"

  required_providers {
    google = {
      source  = "hashicorp/google"
      version = "~> 8.0"
    }
    google-beta = {
      source  = "hashicorp/google-beta"
      version = "~> 8.0"
    }
  }

  # Shared state bucket in the Ergon-Admin project (versioned), one folder per project.
  backend "gcs" {
    bucket = "expanded-origin-396006-tfstate"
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

# Same settings, for the Firebase resources that only the beta provider has.
provider "google-beta" {
  project = var.project_id
  region  = var.region

  billing_project       = var.project_id
  user_project_override = true
}
