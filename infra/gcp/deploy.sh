#!/usr/bin/env bash
# Deploy one environment from images already in Artifact Registry.
#   infra/gcp/deploy.sh <staging|prod> <image tag>
# Order: run the migrations as a Cloud Run job, then the core service, then the worker service,
# then let the Cloud Tasks invoker call the worker. Safe to run again with the same tag.
# Rolling back is a traffic shift to the previous revision, see docs/runbook.md.
set -euo pipefail
. "$(dirname "$0")/config.sh"

environment "${1:?usage: deploy.sh <staging|prod> <image tag>}"
tag="${2:?usage: deploy.sh <staging|prod> <image tag>}"
erp_mode="${ERP_MODE:-fake}"
outbox_mode="${WORKER_OUTBOX_MODE:-off}"
# Background CPU and one warm instance incur idle charges; an owner opts in at deployment.
worker_runtime=(--min-instances 0 --cpu-throttling)
case "$outbox_mode" in
  off) poller_enabled=false ;;
  direct|tasks)
    poller_enabled=true
    worker_runtime=(--min-instances 1 --no-cpu-throttling)
    ;;
  *) echo "WORKER_OUTBOX_MODE must be off, direct or tasks" >&2; exit 1 ;;
esac

core="fieldsure-core${ENV_SUFFIX}"
worker="fieldsure-worker${ENV_SUFFIX}"
job="fieldsure-migrate${ENV_SUFFIX}"
core_image="${REGISTRY}/core:${tag}"
worker_image="${REGISTRY}/worker:${tag}"
project_number="$(gcloud projects describe "$PROJECT" --format 'value(projectNumber)')"
worker_url="https://${worker}-${project_number}.${REGION}.run.app"

run_args=(--project "$PROJECT" --region "$REGION" --set-cloudsql-instances "$SQL_CONNECTION")
database_url="DATABASE_URL=${SECRET_DB_URL}:latest"

gcloud run jobs deploy "$job" "${run_args[@]}" --image "$core_image" \
  --service-account "$SA_CORE" --set-secrets "$database_url" \
  --command python --args=-m,services.core.db.engine --max-retries 0 --task-timeout 300
gcloud run jobs execute "$job" --project "$PROJECT" --region "$REGION" --wait

gcloud run deploy "$core" "${run_args[@]}" --image "$core_image" \
  --service-account "$SA_CORE" --allow-unauthenticated \
  --min-instances 0 --max-instances 5 --cpu 1 --memory 512Mi --timeout 3600 --session-affinity \
  --set-secrets "${database_url},JWT_SIGNING_KEY=${SECRET_JWT_KEY}:latest" \
  --set-env-vars "GCP_PROJECT=${PROJECT},GCP_REGION=${REGION},FIELDSURE_AGENT_ENGINE_ID=${AGENT_ENGINE_ID},GEMINI_LIVE_MODEL=gemini-3.8-live,GEMINI_TEXT_MODEL=gemini-3.8-flash,GEMINI_TEXT_LOCATION=global,GEMINI_DAILY_CAP_USD=8"

worker_env="GCP_PROJECT=${PROJECT},ERP_MODE=${erp_mode},TASKS_OIDC_AUDIENCE=${worker_url},TASKS_INVOKER_EMAIL=${SA_INVOKER},OUTBOX_POLLER_ENABLED=${poller_enabled}"
if [ "$outbox_mode" = tasks ]; then
  queue_path="${TASKS_QUEUE_PATH:-projects/${PROJECT}/locations/${REGION}/queues/fieldsure-outbox}"
  worker_env="${worker_env},TASKS_QUEUE_PATH=${queue_path},WORKER_URL=${worker_url}"
fi
worker_secrets="$database_url"
if [ "$erp_mode" = erpnext ]; then
  worker_env="${worker_env},ERP_BASE_URL=${ERP_BASE_URL:?ERP_BASE_URL is needed for ERP_MODE=erpnext}"
  worker_secrets="${worker_secrets},ERP_API_KEY=${SECRET_ERP_KEY}:latest,ERP_API_SECRET=${SECRET_ERP_SECRET}:latest"
fi
# JSON is also valid YAML. An env file preserves commas in the Sales Order bindings.
worker_env_file="$(mktemp)"
trap 'rm -f "$worker_env_file"' EXIT
python3 - "$worker_env_file" "$worker_env" <<'ENVVARS'
import json
import os
import sys

values = dict(pair.split("=", 1) for pair in sys.argv[2].split(","))
values["ERP_RESERVATION_BINDINGS_JSON"] = os.environ.get("ERP_RESERVATION_BINDINGS_JSON", "{}")
with open(sys.argv[1], "w") as stream:
    json.dump(values, stream)
ENVVARS

gcloud run deploy "$worker" "${run_args[@]}" --image "$worker_image" \
  --service-account "$SA_WORKER" --no-allow-unauthenticated \
  "${worker_runtime[@]}" --max-instances 2 --cpu 1 --memory 512Mi \
  --set-secrets "$worker_secrets" --env-vars-file "$worker_env_file"

gcloud run services add-iam-policy-binding "$worker" --project "$PROJECT" --region "$REGION" \
  --member "serviceAccount:${SA_INVOKER}" --role roles/run.invoker --quiet >/dev/null

core_url="$(gcloud run services describe "$core" --project "$PROJECT" --region "$REGION" \
  --format 'value(status.url)')"
curl --fail --silent --show-error --retry 5 --retry-delay 3 "${core_url}/healthz"
echo
echo "deployed ${tag} to ${1}: core ${core_url}, worker ${worker_url}"
