#!/usr/bin/env bash
# Service accounts and their roles. Safe to run again: it only adds what is missing.
# Costs nothing. The accounts fieldsure-core, fieldsure-worker and fieldsure-tasks-invoker already
# exist; fieldsure-build is new and is the identity Cloud Build runs as.
set -euo pipefail
. "$(dirname "$0")/config.sh"

ensure_account() {
  local id="$1" name="$2"
  gcloud iam service-accounts describe "${id}@${PROJECT}.iam.gserviceaccount.com" \
    --project "$PROJECT" >/dev/null 2>&1 ||
    gcloud iam service-accounts create "$id" --display-name "$name" --project "$PROJECT"
}

grant() {  # grant <member email> <role>
  gcloud projects add-iam-policy-binding "$PROJECT" --member "serviceAccount:$1" --role "$2" \
    --condition=None --quiet >/dev/null
}

ensure_account fieldsure-core "FieldSure core"
ensure_account fieldsure-worker "FieldSure worker"
ensure_account fieldsure-tasks-invoker "FieldSure Cloud Tasks invoker"
ensure_account fieldsure-build "FieldSure Cloud Build"

# Runtime identities (design section 8).
for sa in "$SA_CORE" "$SA_WORKER"; do
  grant "$sa" roles/cloudsql.client
  grant "$sa" roles/aiplatform.user
done
# Core and the Worker recovery poller can enqueue tasks signed as the task invoker.
for sa in "$SA_CORE" "$SA_WORKER"; do
  grant "$sa" roles/cloudtasks.enqueuer
  gcloud iam service-accounts add-iam-policy-binding "$SA_INVOKER" --project "$PROJECT" \
    --member "serviceAccount:$sa" --role roles/iam.serviceAccountUser --quiet >/dev/null
done

# Cloud Build: push images, deploy Cloud Run services and jobs, act as the runtime accounts.
grant "$SA_BUILD" roles/run.admin
grant "$SA_BUILD" roles/artifactregistry.writer
grant "$SA_BUILD" roles/logging.logWriter
grant "$SA_BUILD" roles/storage.objectViewer
grant "$SA_BUILD" roles/cloudscheduler.admin  # staging outbox sweep job (WORKER_OUTBOX_MODE=scheduler)
for sa in "$SA_CORE" "$SA_WORKER" "$SA_INVOKER"; do
  gcloud iam service-accounts add-iam-policy-binding "$sa" --project "$PROJECT" \
    --member "serviceAccount:$SA_BUILD" --role roles/iam.serviceAccountUser --quiet >/dev/null
done

# The invoker's run.invoker on each worker service is granted by deploy.sh, once the service exists.
echo "IAM is in place for project $PROJECT"
