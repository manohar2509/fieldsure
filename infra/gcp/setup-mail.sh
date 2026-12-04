#!/usr/bin/env bash
# Owner-run provisioning only. Read credentials from the environment; never print them.
# Usage after exporting SMTP_USER and SMTP_PASSWORD: setup-mail.sh <staging|prod>
set -euo pipefail
. "$(dirname "$0")/config.sh"
environment "${1:?usage: setup-mail.sh <staging|prod>}"
: "${SMTP_USER:?SMTP_USER is required}"
: "${SMTP_PASSWORD:?SMTP_PASSWORD is required}"

provision_mail_secret() {
  local secret="$1"
  local value="$2"
  if ! gcloud secrets describe "$secret" --project "$PROJECT" >/dev/null 2>&1; then
    gcloud secrets create "$secret" --project "$PROJECT" --replication-policy user-managed \
      --locations "$REGION" >/dev/null
  fi
  # Existing versions are retained. Rotation must be a separate deliberate operation.
  if [ -z "$(gcloud secrets versions list "$secret" --project "$PROJECT" --limit 1 --format 'value(name)')" ]; then
    printf '%s' "$value" | gcloud secrets versions add "$secret" --project "$PROJECT" --data-file=- >/dev/null
  fi
  gcloud secrets add-iam-policy-binding "$secret" --project "$PROJECT" \
    --member "serviceAccount:$SA_CORE" --role roles/secretmanager.secretAccessor \
    --condition=None --quiet >/dev/null
}

provision_mail_secret "$SECRET_SMTP_USER" "$SMTP_USER"
provision_mail_secret "$SECRET_SMTP_PASSWORD" "$SMTP_PASSWORD"
echo "Mail secret bindings prepared for $1. Deploy separately to enable invitation mail."
