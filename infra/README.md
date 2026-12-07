# infra

Terraform for the shared GCP pieces of Chess Wrapped: APIs, budget, Artifact
Registry, Firestore, the `gold` and `wrapped` buckets, the Resend secret, and one
service account per workload.

Everything sits in `us-central1`. That is the region choice that keeps Cloud
Storage inside the Always Free tier (US regions only).

State lives in the shared, versioned bucket `gs://expanded-origin-396006-tfstate`
(Ergon-Admin project) under `chess-wrapped/`. Terraform creates the folder on
first init.

## First time

```bash
PROJECT=eternal-centaur-433623-m1

# 1. Credentials for Terraform (your user, via Application Default Credentials)
gcloud auth application-default login

# 2. Apply
cp terraform.tfvars.example terraform.tfvars
terraform init
terraform plan
terraform apply

# 3. The Resend key (kept out of Terraform state)
printf '%s' "$RESEND_API_KEY" | gcloud secrets versions add resend-api-key \
  --project=$PROJECT --data-file=-
```

## Notes

- The project is shared with another app, so APIs are never disabled on destroy.
- Firestore has delete protection on, and Terraform abandons rather than deletes
  it. Its location can't be changed once created.
- Cloud Tasks queues, Scheduler jobs and the Cloud Run services are added with the
  code that needs them (checklist C3, C5 and E1).
- `render.tf`: the private MP4 render service (`render/`), its queue, and its
  service account, which can only write objects in the `wrapped` bucket.
- `hosting.tf`: Firebase on the project and the Hosting site (D7). Firebase has
  to be added to the project once in the Firebase console first (it accepts the
  Firebase terms, which the API can't); until then `terraform apply` gets a 403
  on `google_firebase_project`. If the console created it, import it:
  `terraform import google_firebase_project.this projects/<project>`.
