#!/usr/bin/env bash
# Owner-run provisioning only. Nothing here has been run. It creates a paid resource.
# Private bucket for service report photos (change request 40).
# Usage: setup-photos.sh <staging|prod>
# Then add REPORT_PHOTO_BUCKET=<printed name> to the Core service environment and deploy.
set -euo pipefail
. "$(dirname "$0")/config.sh"
environment "${1:?usage: setup-photos.sh <staging|prod>}"

BUCKET="${PROJECT}-fieldsure-report-photos-$1"
RETENTION_DAYS="${REPORT_PHOTO_BUCKET_BACKSTOP_DAYS:-0}"

if ! gcloud storage buckets describe "gs://$BUCKET" --project "$PROJECT" >/dev/null 2>&1; then
  # Same region as the rest of the stack, never public, access only by IAM.
  gcloud storage buckets create "gs://$BUCKET" --project "$PROJECT" --location "$REGION" \
    --uniform-bucket-level-access --public-access-prevention
fi

# Core writes and deletes objects. It also signs links as itself, which needs the token creator
# role on its own service account (signBlob), because Cloud Run has no key file.
gcloud storage buckets add-iam-policy-binding "gs://$BUCKET" --project "$PROJECT" \
  --member "serviceAccount:$SA_CORE" --role roles/storage.objectAdmin --condition=None --quiet >/dev/null
gcloud iam service-accounts add-iam-policy-binding "$SA_CORE" --project "$PROJECT" \
  --member "serviceAccount:$SA_CORE" --role roles/iam.serviceAccountTokenCreator --quiet >/dev/null

# Retention is a FieldSure setting (REPORT_PHOTO_RETENTION_MONTHS, default 12). No lifecycle rule
# deletes anything by default; set REPORT_PHOTO_BUCKET_BACKSTOP_DAYS only if the owner wants a
# hard backstop in the bucket as well.
if [ "$RETENTION_DAYS" != "0" ]; then
  printf '{"rule":[{"action":{"type":"Delete"},"condition":{"age":%s}}]}' "$RETENTION_DAYS" \
    | gcloud storage buckets update "gs://$BUCKET" --project "$PROJECT" --lifecycle-file=/dev/stdin
fi

echo "REPORT_PHOTO_BUCKET=$BUCKET"
