#!/usr/bin/env bash
# Load the synthetic demo data into the STAGING database: users, jobs, parts and stock.
#   infra/gcp/seed-staging.sh
# It empties the demo tables first (the seed's reset), so it is for staging only and takes no
# argument. It runs the migration job's image with a different command; no new resource is created.
# A deploy never seeds, so users that ops invited in staging survive a deploy.
set -euo pipefail
. "$(dirname "$0")/config.sh"
environment staging
gcloud run jobs execute "fieldsure-migrate${ENV_SUFFIX}" --project "$PROJECT" --region "$REGION" \
  --args=-m,services.core.db.seed --wait
