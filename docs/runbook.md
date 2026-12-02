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
