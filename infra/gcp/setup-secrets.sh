#!/usr/bin/env bash
# Secret Manager secrets and who may read them. Safe to run again: existing secrets and their
# versions are left alone, so this never rotates a value. Values are generated or read from the
# environment and are never printed.
#
# Needs the Secret Manager API on. Cost: Secret Manager gives 6 active versions a month free and
# charges $0.06 for each further one, so these 7 secrets cost a few cents a month at most.
#
# The ERP key and secret come from ERP_API_KEY and ERP_API_SECRET in the environment of whoever
# runs this. If they are unset, those two secrets are created without a version. Deploy with
# ERP_MODE=fake (the default) until they have one.
set -euo pipefail
. "$(dirname "$0")/config.sh"

ensure_secret() {
  gcloud secrets describe "$1" --project "$PROJECT" >/dev/null 2>&1 ||
    gcloud secrets create "$1" --project "$PROJECT" --replication-policy user-managed \
      --locations "$REGION" >/dev/null
}

has_version() {
  [ -n "$(gcloud secrets versions list "$1" --project "$PROJECT" --limit 1 --format 'value(name)')" ]
}

add_version_if_missing() {  # add_version_if_missing <secret> <value>; the value is read from stdin
  if has_version "$1"; then cat >/dev/null; else gcloud secrets versions add "$1" --project "$PROJECT" --data-file=- >/dev/null; fi
}

readers() {  # readers <secret> <member email>...
  local secret="$1"; shift
  for member in "$@"; do
    gcloud secrets add-iam-policy-binding "$secret" --project "$PROJECT" \
      --member "serviceAccount:$member" --role roles/secretmanager.secretAccessor \
      --condition=None --quiet >/dev/null
  done
}

ensure_secret "$SECRET_DB_PASSWORD"
ensure_secret "$SECRET_JWT_KEY"
ensure_secret "$SECRET_ERP_KEY"
ensure_secret "$SECRET_ERP_SECRET"

openssl rand -hex 24 | add_version_if_missing "$SECRET_DB_PASSWORD"
openssl rand -hex 32 | add_version_if_missing "$SECRET_JWT_KEY"
if [ -n "${ERP_API_KEY:-}" ] && [ -n "${ERP_API_SECRET:-}" ]; then
  printf '%s' "$ERP_API_KEY" | add_version_if_missing "$SECRET_ERP_KEY"
  printf '%s' "$ERP_API_SECRET" | add_version_if_missing "$SECRET_ERP_SECRET"
fi

# One database URL secret per environment. The password is hex, so it needs no URL escaping.
password="$(gcloud secrets versions access latest --secret "$SECRET_DB_PASSWORD" --project "$PROJECT")"
for env in staging prod; do
  environment "$env"
  ensure_secret "$SECRET_DB_URL"
  printf 'postgresql+psycopg://%s:%s@/%s?host=/cloudsql/%s' \
    "$SQL_USER" "$password" "$DB_NAME" "$SQL_CONNECTION" | add_version_if_missing "$SECRET_DB_URL"
  readers "$SECRET_DB_URL" "$SA_CORE" "$SA_WORKER"
done
unset password

readers "$SECRET_JWT_KEY" "$SA_CORE"
readers "$SECRET_ERP_KEY" "$SA_WORKER"
readers "$SECRET_ERP_SECRET" "$SA_WORKER"
echo "secrets are in place for project $PROJECT"
