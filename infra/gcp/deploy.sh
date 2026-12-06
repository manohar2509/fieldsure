#!/usr/bin/env bash
# Deploy one environment from images already in Artifact Registry.
#   infra/gcp/deploy.sh <staging|prod> <image tag>
# Order: run the migrations as a Cloud Run job, then the core service, then the worker service,
# then let the Cloud Tasks invoker call the worker. Safe to run again with the same tag.
# Old revisions are deleted after a deploy, so rolling back is a redeploy of an earlier image tag.
set -euo pipefail
. "$(dirname "$0")/config.sh"

environment "${1:?usage: deploy.sh <staging|prod> <image tag>}"
tag="${2:?usage: deploy.sh <staging|prod> <image tag>}"
# Demo login lets anyone pick a seeded user. It is on for staging and must never be on in prod.
case "$1" in
  staging) demo_login="${DEMO_LOGIN_ENABLED:-true}" ;;
  prod)    demo_login="${DEMO_LOGIN_ENABLED:-false}" ;;
esac
if [ "$1" = prod ] && [ "$demo_login" != false ]; then
  echo "DEMO_LOGIN_ENABLED must be false in prod" >&2
  exit 1
fi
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
  # Staging only: Cloud Scheduler calls /tasks/reconcile each minute. The worker stays at zero
  # minimum instances with request CPU, so it costs close to nothing (docs/runbook.md).
  scheduler)
    if [ "$1" != staging ]; then echo "WORKER_OUTBOX_MODE=scheduler is for staging only" >&2; exit 1; fi
    poller_enabled=false
    ;;
  *) echo "WORKER_OUTBOX_MODE must be off, direct, tasks or scheduler" >&2; exit 1 ;;
esac

# Writes KEY=VALUE arguments as a JSON env file (JSON is valid YAML). It splits on the first "="
# only, so a value such as a list of emails or a JSON object may contain commas.
write_env_file() {
  local file="$1"
  shift
  python3 - "$file" "$@" <<'ENVVARS'
import json
import sys

with open(sys.argv[1], "w") as stream:
    json.dump(dict(arg.split("=", 1) for arg in sys.argv[2:]), stream)
ENVVARS
}

core="fieldsure-core${ENV_SUFFIX}"
worker="fieldsure-worker${ENV_SUFFIX}"
job="fieldsure-migrate${ENV_SUFFIX}"
core_image="${REGISTRY}/core:${tag}"
worker_image="${REGISTRY}/worker:${tag}"
web="fieldsure-web${ENV_SUFFIX}"
web_image="${REGISTRY}/web:${tag}"
project_number="$(gcloud projects describe "$PROJECT" --format 'value(projectNumber)')"
worker_url="https://${worker}-${project_number}.${REGION}.run.app"

run_args=(--project "$PROJECT" --region "$REGION" --set-cloudsql-instances "$SQL_CONNECTION")
database_url="DATABASE_URL=${SECRET_DB_URL}:latest"

# The database is small and each instance keeps its pool open, so each instance holds few.
db_pool=("DB_POOL_SIZE=${DB_POOL_SIZE:-2}" "DB_MAX_OVERFLOW=${DB_MAX_OVERFLOW:-0}" "DB_POOL_TIMEOUT=${DB_POOL_TIMEOUT:-5}")

core_env_file="$(mktemp)"
worker_env_file="$(mktemp)"
trap 'rm -f "$core_env_file" "$worker_env_file"' EXIT
write_env_file "$core_env_file" \
  "GCP_PROJECT=${PROJECT}" "GCP_REGION=${REGION}" "FIELDSURE_AGENT_ENGINE_ID=${AGENT_ENGINE_ID}" \
  "STOCK_REFRESH_WORKER_URL=${worker_url}" \
  "GEMINI_LIVE_MODEL=gemini-3.8-live" "GEMINI_TEXT_MODEL=gemini-3.8-flash" \
  "GEMINI_TEXT_LOCATION=global" "GEMINI_DAILY_CAP_USD=8" \
  "GOOGLE_OAUTH_CLIENT_ID=${GOOGLE_OAUTH_CLIENT_ID:-}" \
  "BOOTSTRAP_OPS_EMAILS=${BOOTSTRAP_OPS_EMAILS:-}" "DEMO_LOGIN_ENABLED=${demo_login}" \
  "${db_pool[@]}"

# Preserve configured mail settings on later deploys; disabling mail is explicit.
# Only the resolver's allow-list is merged, never credentials or unrelated values.
existing_core="$(gcloud run services list --project "$PROJECT" --region "$REGION" \
  --filter="metadata.name=${core}" --format=json)"
printf '%s' "$existing_core" | python3 "$(dirname "$0")/mail_env.py" "$core_env_file" \
  "https://${web}-${project_number}.${REGION}.run.app"
unset existing_core
smtp_host="$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["SMTP_HOST"])' "$core_env_file")"
core_secrets="${database_url},JWT_SIGNING_KEY=${SECRET_JWT_KEY}:latest"
if [ -n "$smtp_host" ]; then
  # Fail before migrations if the owner has not provisioned the mail secrets yet.
  for secret in "$SECRET_SMTP_USER" "$SECRET_SMTP_PASSWORD"; do
    gcloud secrets versions describe latest --secret "$secret" --project "$PROJECT" >/dev/null
  done
  core_secrets="${core_secrets},SMTP_USER=${SECRET_SMTP_USER}:latest,SMTP_PASSWORD=${SECRET_SMTP_PASSWORD}:latest"
fi

gcloud run jobs deploy "$job" "${run_args[@]}" --image "$core_image" \
  --service-account "$SA_CORE" --set-secrets "$database_url" \
  --command python --args=-m,services.core.db.engine --max-retries 0 --task-timeout 300
gcloud run jobs execute "$job" --project "$PROJECT" --region "$REGION" --wait

gcloud run deploy "$core" "${run_args[@]}" --image "$core_image" \
  --service-account "$SA_CORE" --allow-unauthenticated \
  --min-instances 0 --max 2 --max-instances 2 --concurrency 40 --cpu 1 --memory 512Mi --timeout 3600 --session-affinity \
  --set-secrets "$core_secrets" \
  --env-vars-file "$core_env_file"

worker_env=("${db_pool[@]}" "GCP_PROJECT=${PROJECT}" "ERP_MODE=${erp_mode}" "TASKS_OIDC_AUDIENCE=${worker_url}"
  "TASKS_INVOKER_EMAIL=${SA_INVOKER}" "CORE_INVOKER_EMAIL=${SA_CORE}"
  "OUTBOX_POLLER_ENABLED=${poller_enabled}")
if [ "$outbox_mode" = tasks ]; then
  queue_path="${TASKS_QUEUE_PATH:-projects/${PROJECT}/locations/${REGION}/queues/fieldsure-outbox}"
  worker_env+=("TASKS_QUEUE_PATH=${queue_path}" "WORKER_URL=${worker_url}")
fi
worker_secrets="$database_url"
if [ "$erp_mode" = erpnext ]; then
  worker_env+=("ERP_BASE_URL=${ERP_BASE_URL:?ERP_BASE_URL is needed for ERP_MODE=erpnext}")
  for key in ERP_COMPANY ERP_COST_CENTER ERP_INCOME_ACCOUNT ERP_DEBIT_TO; do
    [ -z "${!key:-}" ] || worker_env+=("${key}=${!key}")
  done
  worker_secrets="${worker_secrets},ERP_API_KEY=${SECRET_ERP_KEY}:latest,ERP_API_SECRET=${SECRET_ERP_SECRET}:latest"
fi
bindings="${ERP_RESERVATION_BINDINGS_JSON:-}"
[ -n "$bindings" ] || bindings='{}'
warehouses="${ERP_WAREHOUSE_MAP_JSON:-}"
[ -n "$warehouses" ] || warehouses='{}'
write_env_file "$worker_env_file" "${worker_env[@]}" "ERP_RESERVATION_BINDINGS_JSON=${bindings}" \
  "ERP_WAREHOUSE_MAP_JSON=${warehouses}"

gcloud run deploy "$worker" "${run_args[@]}" --image "$worker_image" \
  --service-account "$SA_WORKER" --no-allow-unauthenticated \
  "${worker_runtime[@]}" --max 1 --max-instances 1 --concurrency 2 --cpu 1 --memory 512Mi \
  --set-secrets "$worker_secrets" --env-vars-file "$worker_env_file"

for caller in "$SA_INVOKER" "$SA_CORE"; do
  gcloud run services add-iam-policy-binding "$worker" --project "$PROJECT" --region "$REGION" \
    --member "serviceAccount:${caller}" --role roles/run.invoker --quiet >/dev/null
done

# The sweep job exists only in staging. scheduler mode creates or updates it; any other mode pauses
# a job that is already there, so redeploying with off is the way to switch delivery off.
if [ "$1" = staging ]; then
  sweep="fieldsure-outbox-sweep${ENV_SUFFIX}"
  sweep_exists=false
  gcloud scheduler jobs describe "$sweep" --project "$PROJECT" --location "$REGION" \
    >/dev/null 2>&1 && sweep_exists=true
  if [ "$outbox_mode" = scheduler ]; then
    sweep_args=(--project "$PROJECT" --location "$REGION" --schedule "* * * * *"
      --uri "${worker_url}/tasks/reconcile" --http-method POST
      --oidc-service-account-email "$SA_INVOKER" --oidc-token-audience "$worker_url"
      --attempt-deadline 180s --max-retry-attempts 0)
    if [ "$sweep_exists" = true ]; then
      gcloud scheduler jobs update http "$sweep" "${sweep_args[@]}"
      gcloud scheduler jobs resume "$sweep" --project "$PROJECT" --location "$REGION"
    else
      gcloud scheduler jobs create http "$sweep" "${sweep_args[@]}"
    fi
  elif [ "$sweep_exists" = true ]; then
    gcloud scheduler jobs pause "$sweep" --project "$PROJECT" --location "$REGION"
  fi
fi

core_url="$(gcloud run services describe "$core" --project "$PROJECT" --region "$REGION" \
  --format 'value(status.url)')"
# The web service is nginx with the built app. It runs as the invoker account, which holds no data
# access, and forwards /v1 to core so the browser has one origin.
gcloud run deploy "$web" --project "$PROJECT" --region "$REGION" --image "$web_image" \
  --service-account "$SA_INVOKER" --allow-unauthenticated \
  --min-instances 0 --max-instances 3 --cpu 1 --memory 256Mi --timeout 3600 \
  --set-env-vars "CORE_HOST=${core_url#https://}"
web_url="$(gcloud run services describe "$web" --project "$PROJECT" --region "$REGION" \
  --format 'value(status.url)')"
curl --fail --silent --show-error --retry 5 --retry-delay 3 "${web_url}/v1/auth/config" >/dev/null

# Old revisions are not removed by a deploy, and an old core instance can keep serving a browser
# that has session affinity to it, holding database connections. Delete every revision that is not
# taking traffic, so only the new one is left. Rolling back is a redeploy of an earlier image tag.
prune_revisions() {
  local service="$1" keep revision
  keep="$(gcloud run services describe "$service" --project "$PROJECT" --region "$REGION" \
    --format 'value(status.traffic[].revisionName)' | tr ';,' '\n\n')"
  for revision in $(gcloud run revisions list --service "$service" --project "$PROJECT" \
    --region "$REGION" --format 'value(metadata.name)'); do
    if ! printf '%s\n' "$keep" | grep -qx "$revision"; then
      gcloud run revisions delete "$revision" --project "$PROJECT" --region "$REGION" --quiet >/dev/null
    fi
  done
}
for service in "$core" "$worker" "$web"; do prune_revisions "$service"; done

# Cloud Run's front end reserves /healthz: a request from outside never reaches the app and gets
# Google's own 404 page. So the probe uses a public route that also shows the new revision is
# serving the auth routes. The worker is private; Cloud Run's own startup check covers it.
curl --fail --silent --show-error --retry 5 --retry-delay 3 "${core_url}/v1/auth/config"
echo
echo "deployed ${tag} to ${1}: web ${web_url}, core ${core_url}, worker ${worker_url}"
