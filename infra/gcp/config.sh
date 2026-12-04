# Names shared by the scripts in this folder. Sourced, never run. Nothing here is secret.
PROJECT="${GCP_PROJECT:-vaani-field-copilot-2026}"
REGION="${GCP_REGION:-asia-south1}"
REPO="fieldsure-images"
REGISTRY="${REGION}-docker.pkg.dev/${PROJECT}/${REPO}"

SQL_INSTANCE="fieldsure-db"
SQL_CONNECTION="${PROJECT}:${REGION}:${SQL_INSTANCE}"
SQL_USER="fieldsure"

SA_CORE="fieldsure-core@${PROJECT}.iam.gserviceaccount.com"
SA_WORKER="fieldsure-worker@${PROJECT}.iam.gserviceaccount.com"
SA_INVOKER="fieldsure-tasks-invoker@${PROJECT}.iam.gserviceaccount.com"
SA_BUILD="fieldsure-build@${PROJECT}.iam.gserviceaccount.com"

AGENT_ENGINE_ID="6461513177090752512"  # instance fieldsure-sessions, see docs/architecture.md

SECRET_DB_PASSWORD="fieldsure-db-password"
SECRET_JWT_KEY="fieldsure-jwt-signing-key"
SECRET_ERP_KEY="fieldsure-erp-api-key"
SECRET_ERP_SECRET="fieldsure-erp-api-secret"

# staging and prod are separate Cloud Run services and separate databases on one instance.
environment() {
  case "$1" in
    staging) ENV_SUFFIX="-staging"; DB_NAME="fieldsure_staging" ;;
    prod)    ENV_SUFFIX="";         DB_NAME="fieldsure_prod" ;;
    *) echo "environment must be staging or prod, not '$1'" >&2; return 1 ;;
  esac
  SECRET_DB_URL="fieldsure-database-url-$1"
  SECRET_SMTP_USER="fieldsure-smtp-user-$1"
  SECRET_SMTP_PASSWORD="fieldsure-smtp-password-$1"
}
