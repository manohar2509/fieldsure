.PHONY: db-up db-down db-reset migrate dev test test-integrity lint deploy-staging seed-staging promote reset-demo
.PHONY: web-install web-api web-lint web-test web-build
# Host-side commands reach the compose database on localhost. Override DB_URL for another one.
DB_URL ?= postgresql+psycopg://fieldsure:fieldsure@localhost:$(or $(FIELDSURE_DB_PORT),5432)/fieldsure
ADMIN_URL ?= postgresql+psycopg://fieldsure:fieldsure@localhost:$(or $(FIELDSURE_DB_PORT),5432)/postgres

db-up:
	docker compose up -d --wait db
db-down:
	docker compose down
db-reset:  ## wipes the local database volume
	docker compose down -v
	docker compose up -d --wait db
migrate: db-up
	DATABASE_URL=$(DB_URL) python -m services.core.db.engine
dev:
	docker compose up --build
test:
	python -m pytest -m "not integrity and not erp" -q
test-integrity: db-up  ## each test module gets its own throwaway database on the compose Postgres
	FIELDSURE_TEST_PG_ADMIN_URL=$(ADMIN_URL) python -m pytest -m integrity -q
lint:
	ruff check .
	mypy
deploy-staging:  ## tests, builds and deploys to staging; prints the image tag (the build id)
	infra/gcp/submit.sh staging
deploy-staging-fast:  ## builds with cache and deploys to staging without re-running Cloud Build tests
	infra/gcp/submit.sh staging-fast
seed-staging:  ## loads the synthetic demo data into the staging database (empties its demo tables)
	infra/gcp/seed-staging.sh
promote:  ## usage: make promote TAG=<build id of a staging deploy>
	infra/gcp/submit.sh prod $(or $(TAG),$(error TAG is required, for example make promote TAG=<build id>))
reset-demo: migrate
	DATABASE_URL=$(DB_URL) python -m services.core.db.seed

web-install:
	cd apps/web && npm ci
web-api:  ## writes the gitignored TypeScript types from Core's OpenAPI (needs the Python deps)
	cd apps/web && npm run gen:api
web-lint: web-api
	cd apps/web && npm run lint && npm run typecheck
web-test:
	cd apps/web && npm test
web-build: web-api
	cd apps/web && npm run build

.PHONY: ablation
ablation: db-up  ## governed vs ungoverned arms on a throwaway database; prints the failures/runs table
	FIELDSURE_TEST_PG_ADMIN_URL=$(ADMIN_URL) python -m eval.ablation $(ABLATION_ARGS)
