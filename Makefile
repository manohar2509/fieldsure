.PHONY: dev test test-integrity lint deploy-staging promote reset-demo
dev:
	docker compose up --build
test:
	python -m pytest -m "not integrity and not erp" -q
test-integrity:
	python -m pytest -m integrity -q
lint:
	ruff check .
deploy-staging:
	gcloud builds submit --config infra/gcp/cloudbuild.yaml --substitutions=_ENV=staging
promote:
	gcloud builds submit --config infra/gcp/cloudbuild.yaml --substitutions=_ENV=prod
reset-demo:
	@echo "implemented in M1: POST /v1/admin/reset"
