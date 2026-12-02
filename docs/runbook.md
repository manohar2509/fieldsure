# Runbook (filled in during M1 to M5)
Deploy: `make deploy-staging`, run smoke, then `make promote`. Roll back: shift Cloud Run traffic to the previous revision. Reset demo: `make reset-demo`. Rotate keys: Secret Manager, then redeploy.
