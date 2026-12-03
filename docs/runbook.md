# Runbook (filled in during M1 to M5)
Deploy: `make deploy-staging`, run smoke, then `make promote`. Roll back: shift Cloud Run traffic to the previous revision. Reset demo: `make reset-demo`. Rotate keys: Secret Manager, then redeploy.

## Gemini access check (2 Dec 2026)
Project `vaani-field-copilot-2026`, Application Default Credentials, no API key.

| Model | asia-south1 | us-central1 | global |
|---|---|---|---|
| `gemini-3.8-live` (primary voice) | works | works | not tested |
| `gemini-live-2.5-flash-native-audio` (fallback voice) | fails | works | not tested |
| `gemini-3.8-flash` (English reports) | not available | not found | works |
| `gemini-3.5-flash` | works | listed | not tested |

What this means:
- Core runs in asia-south1 and uses `gemini-3.8-live` there.
- The fallback Live model only works from us-central1. Use it cross-region as an emergency path, and expect higher latency.
- Call `gemini-3.8-flash` through the `global` location (`GEMINI_TEXT_LOCATION=global`). `gemini-3.5-flash` is the regional alternative.
- Still to check: Live tool calling and server event injection (Gate 0).

## GCP resources created
- Billing budget `fieldsure-100usd`: INR 8,800 (about $100), alerts at 25%, 50%, 75% and 100%. Alerts only notify.
- Service accounts: `fieldsure-core`, `fieldsure-worker`, `fieldsure-tasks-invoker`. The invoker gets `run.invoker` on the worker service once it exists.
- Artifact Registry `fieldsure-images` and Cloud Tasks queue `fieldsure-outbox`, both in asia-south1.
- Not created yet: Cloud SQL, Cloud Run services, secrets.

## Local database (Docker) and Cloud SQL later

Locally the database is a Postgres 16 container from `docker-compose.yml`, with its data in the
`pgdata` volume. The code only ever reads `DATABASE_URL`, so moving to Cloud SQL changes that one
value and nothing else.

| Command | What it does |
|---|---|
| `make db-up` | Start the Postgres container and wait until it is healthy |
| `make migrate` | Apply the Alembic migrations to it |
| `make reset-demo` | Migrate, then reload the demo data (empties the demo tables) |
| `make test-integrity` | Run the real-Postgres tests. Each test module gets its own throwaway database on this container, so the dev data is not touched |
| `make dev` | Start the whole stack. The core container runs the migrations on start |
| `make db-down` / `make db-reset` | Stop it / stop it and delete the data volume |

Set `FIELDSURE_DB_PORT` if another Postgres already uses port 5432.

Cloud SQL (not created yet; about $8 to $10 a month while it runs, so ask first):
- Instance `fieldsure-db`, databases `fieldsure_staging` and `fieldsure_prod`.
- On Cloud Run, attach the instance and use the socket URL, for example
  `postgresql+psycopg://USER:PASSWORD@/fieldsure_prod?host=/cloudsql/vaani-field-copilot-2026:asia-south1:fieldsure-db`.
  The password comes from Secret Manager as an environment variable.
- Run the migrations as a one-off job or through the Cloud SQL Auth Proxy with
  `make migrate DB_URL=...`. Do not rely on the app container for production migrations.


## Worker and platform (M1)

### ERP adapters (`services/worker/erp`)
- `ERP_MODE=fake` (default) uses `FakeErpAdapter`: stock equals the demo seed (van V-17 has RF-410A
  5000 g, the depot has PT-01 1), and a repeated write with the same event id returns the same record.
- `ERP_MODE=erpnext` uses `ErpNextAdapter` and needs `ERP_BASE_URL`, `ERP_API_KEY` and
  `ERP_API_SECRET`. M1 builds `get_stock` only (Frappe `Bin`, actual and reserved quantity). Writes
  raise `NotImplementedError` until M2.
- An ERPNext item code is our part id and an ERPNext warehouse name is our warehouse id. Quantities
  must be whole base units; a fraction is refused, not rounded.
- Reads time out after 3 s to connect and 5 s to read, and are tried 3 times on a timeout, a 429 or
  a 5xx. Any other 4xx, or a reply that is not the expected JSON, is `ErpRejected` at once.

### Stock mirror (`services/worker/stock/mirror.py`)
`stock_for_job(conn, erp, work_order_id)` reads the stock of the parts fitted to the job's equipment
and replaces their `stock_mirror` rows. If the ERP is unreachable, rows under 60 seconds old are
used and `from_mirror` is true, but only when every part has one; otherwise `ErpUnavailable`
("ask the technician to wait"). A refused request (`ErpRejected`) never falls back to the mirror.
Nothing calls it yet: see change request 8 in `docs/change-requests.md`.

### Worker app
Run it with `uvicorn services.worker.main:app` or `docker compose up worker`. `/healthz` is open.
`/tasks/*` need a Google ID token from `fieldsure-tasks-invoker` and answer 501 until M2 and M4.
Set `TASKS_OIDC_AUDIENCE` (the worker's URL) and `TASKS_INVOKER_EMAIL`; without them the task
routes answer 503. `deploy.sh` sets both.

### Checks
`make lint`, `make test` and `make test-integrity` cover the worker. `tests/unit/test_architecture.py`
holds the worker layer rules, and `test_no_bare_sql.py` scans the worker too.

### Pipeline and GCP setup (`infra/gcp`)
Written and read through, never run (3 Dec 2026). `gcloud` flags were checked against `--help` only.
Run once, in this order, after the owner approves the costs:

| Step | Script | What it does | Cost |
|---|---|---|---|
| 1 | `setup-iam.sh` | Creates `fieldsure-build`, grants the roles each account needs | none |
| 2 | `setup-secrets.sh` | DB password, JWT key, database URLs, ERP key slots in Secret Manager | cents |
| 3 | `setup-cloudsql.sh` | Instance `fieldsure-db`, databases `fieldsure_staging` and `fieldsure_prod`, user | about $10 to $12 a month |
| 4 | `make deploy-staging` | `cloudbuild.yaml`: lint, tests, build, push, then `deploy.sh staging` | free tier |
| 5 | `make promote TAG=<build id>` | `promote.yaml`: `deploy.sh prod` with an image from staging | none |

`deploy.sh` runs the migrations as a Cloud Run job, deploys core (public, JWT) and worker (private),
and lets the invoker call the worker. Services and secrets are named `fieldsure-core`,
`fieldsure-worker` (prod) and the same with `-staging`. Staging runs `ERP_MODE=fake` unless
`_ERP_MODE=erpnext` and `_ERP_BASE_URL` are passed to the build. Roll back by shifting traffic to the
previous revision:

```bash
gcloud run services update-traffic fieldsure-core --region asia-south1 --to-revisions=<revision>=100
```

Not built yet: the smoke test step (M2 onward), Cloud Scheduler, monitoring and alerts.
