#!/usr/bin/env bash
# Start a Cloud Build: tests, build and deploy to staging, or put an image that already runs on
# staging into prod.
#   infra/gcp/submit.sh staging
#   infra/gcp/submit.sh prod <image tag>
# GOOGLE_OAUTH_CLIENT_ID and BOOTSTRAP_OPS_EMAILS come from the environment or, if unset, from the
# local .env (gitignored). They are passed as build substitutions, never written to the repo.
# The "^|^" prefix makes "|" the separator, so a list of emails can contain commas.
set -euo pipefail
cd "$(dirname "$0")/../.."
. infra/gcp/config.sh

usage="usage: submit.sh staging | submit.sh staging-fast | submit.sh prod <image tag>"
target="${1:?$usage}"

env_value() {
  [ -f .env ] || return 0
  grep -E "^$1=" .env | head -1 | cut -d= -f2- | sed -e 's/^"//' -e 's/"$//' -e "s/^'//" -e "s/'\$//" || true
}
client_id="${GOOGLE_OAUTH_CLIENT_ID:-$(env_value GOOGLE_OAUTH_CLIENT_ID)}"
emails="${BOOTSTRAP_OPS_EMAILS:-$(env_value BOOTSTRAP_OPS_EMAILS)}"
substitutions="^|^_GOOGLE_OAUTH_CLIENT_ID=${client_id}|_BOOTSTRAP_OPS_EMAILS=${emails}"
# Mail credentials never enter Cloud Build substitutions; deploy binds Secret Manager references.
for key in SMTP_ENABLED SMTP_HOST SMTP_PORT SMTP_FROM APP_PUBLIC_URL; do
  value="${!key:-$(env_value "$key")}"
  # A developer's .env usually points at localhost; cloud links default to the deployed web URL.
  if [ "$key" = APP_PUBLIC_URL ] && [ -z "${APP_PUBLIC_URL:-}" ]; then
    case "$value" in http://localhost:*|http://127.0.0.1:*) value="" ;; esac
  fi
  case "$value" in
    *'|'*|*$'\n'*|*$'\r'*) echo "Invalid configuration for $key" >&2; exit 1 ;;
  esac
  if [ -n "$value" ]; then substitutions="${substitutions}|_${key}=${value}"; fi
done

# ERP settings are not secrets (the key and secret stay in Secret Manager). Prod keeps promote.yaml.
if [ "$target" != prod ]; then
  for key in ERP_MODE ERP_BASE_URL ERP_RESERVATION_BINDINGS_JSON ERP_WAREHOUSE_MAP_JSON ERP_COMPANY \
      ERP_COST_CENTER ERP_INCOME_ACCOUNT ERP_DEBIT_TO ERP_GST_ACCOUNT; do
    value="${!key:-$(env_value "$key")}"
    case "$value" in
      *'|'*|*$'\n'*|*$'\r'*) echo "Invalid configuration for $key" >&2; exit 1 ;;
    esac
    if [ -n "$value" ]; then substitutions="${substitutions}|_${key}=${value}"; fi
  done
fi

# Background delivery is opt in and staging only: prod keeps what promote.yaml says.
outbox_mode="${WORKER_OUTBOX_MODE:-}"
case "$outbox_mode:$target" in
  :*) ;;
  off:staging*|direct:staging*|tasks:staging*|scheduler:staging*)
    substitutions="${substitutions}|_WORKER_OUTBOX_MODE=${outbox_mode}" ;;
  *) echo "WORKER_OUTBOX_MODE must be off, direct, tasks or scheduler, and applies to staging only" >&2
     exit 1 ;;
esac

case "$target" in
  staging) config=infra/gcp/cloudbuild.yaml ;;
  staging-fast) config=infra/gcp/cloudbuild-fast.yaml ;;
  prod)
    tag="${2:?$usage}"
    config=infra/gcp/promote.yaml
    substitutions="${substitutions}|_TAG=${tag}"
    ;;
  *) echo "$usage" >&2; exit 1 ;;
esac

gcloud builds submit --project "$PROJECT" --config "$config" --substitutions "$substitutions"
