#!/usr/bin/env bash
# The Cloud SQL instance, both databases and the application user. Safe to run again.
#
# COSTS MONEY: db-f1-micro with 10 GB SSD runs about $10 to $12 a month while it exists, whether
# or not it is used. The owner approves this before anyone runs the script.
#
# One instance, two databases (fieldsure_staging, fieldsure_prod), no high availability, daily
# backups, deletion protection on. It has a public IP but no authorised networks, so only Cloud
# Run (through the Cloud SQL attachment and the cloudsql.client role) can connect. A private IP
# would need a VPC connector for Cloud Run, which costs more.
# Run setup-secrets.sh first: the application user's password comes from Secret Manager.
set -euo pipefail
. "$(dirname "$0")/config.sh"

gcloud sql instances describe "$SQL_INSTANCE" --project "$PROJECT" >/dev/null 2>&1 ||
  gcloud sql instances create "$SQL_INSTANCE" --project "$PROJECT" --region "$REGION" \
    --database-version POSTGRES_16 --edition ENTERPRISE --tier db-f1-micro \
    --availability-type zonal --storage-type SSD --storage-size 10 --no-storage-auto-increase \
    --backup --backup-start-time 21:00 --deletion-protection

for env in staging prod; do
  environment "$env"
  gcloud sql databases describe "$DB_NAME" --instance "$SQL_INSTANCE" --project "$PROJECT" \
    >/dev/null 2>&1 ||
    gcloud sql databases create "$DB_NAME" --instance "$SQL_INSTANCE" --project "$PROJECT"
done

password="$(gcloud secrets versions access latest --secret "$SECRET_DB_PASSWORD" --project "$PROJECT")"
if gcloud sql users list --instance "$SQL_INSTANCE" --project "$PROJECT" --format 'value(name)' |
    grep -qx "$SQL_USER"; then
  gcloud sql users set-password "$SQL_USER" --instance "$SQL_INSTANCE" --project "$PROJECT" \
    --password "$password" >/dev/null
else
  gcloud sql users create "$SQL_USER" --instance "$SQL_INSTANCE" --project "$PROJECT" \
    --password "$password" >/dev/null
fi
unset password
echo "Cloud SQL $SQL_CONNECTION is ready"
