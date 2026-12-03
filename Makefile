.PHONY: migrate dev test test-integrity lint deploy-staging promote reset-demo
migrate:
	python -m services.core.db.engine
dev:
	docker compose up --build
test:
	python -m pytest -m "not integrity and not erp" -q
test-integrity:
	python -m pytest -m integrity -q
lint:
	ruff check .
	mypy
deploy-staging:
	gcloud builds submit --config infra/gcp/cloudbuild.yaml --substitutions=_ENV=staging
promote:
	gcloud builds submit --config infra/gcp/cloudbuild.yaml --substitutions=_ENV=prod
reset-demo:
	python -m services.core.db.seed
