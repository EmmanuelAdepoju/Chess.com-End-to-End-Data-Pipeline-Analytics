# infra

Terraform for the shared GCP pieces of Chess Wrapped: APIs, budget, Artifact
Registry, Firestore, the `gold` and `wrapped` buckets, the Resend secret, and one
service account per workload.

Everything sits in `us-central1`. That is the region choice that keeps Cloud
Storage inside the Always Free tier (US regions only).

## First time

```bash
PROJECT=eternal-centaur-433623-m1

# 1. Credentials for Terraform (your user, via Application Default Credentials)
gcloud auth application-default login
gcloud auth application-default set-quota-project $PROJECT

# 2. State bucket, created once by hand (Terraform can't create its own backend)
gcloud storage buckets create gs://$PROJECT-tfstate \
  --project=$PROJECT --location=us-central1 \
  --uniform-bucket-level-access --public-access-prevention
gcloud storage buckets update gs://$PROJECT-tfstate --versioning

# 3. Apply
cp terraform.tfvars.example terraform.tfvars
terraform init -backend-config="bucket=$PROJECT-tfstate"
terraform plan
terraform apply

# 4. The Resend key (kept out of Terraform state)
printf '%s' "$RESEND_API_KEY" | gcloud secrets versions add resend-api-key \
  --project=$PROJECT --data-file=-
```

## Notes

- The project is shared with another app, so APIs are never disabled on destroy.
- Firestore has delete protection on, and Terraform abandons rather than deletes
  it. Its location can't be changed once created.
- Cloud Tasks queues, Scheduler jobs and the Cloud Run services are added with the
  code that needs them (checklist C3, C5 and E1).
