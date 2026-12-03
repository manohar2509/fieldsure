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


## Web app (`apps/web`)

React, Vite and TypeScript (strict). Screens: `/tech` (jobs, live draft, microphone), `/manager`
(jobs and drafts, read only until M2) and `/ops` (event timeline, job and draft panel).

API types are generated from Core's OpenAPI and are not committed. Event names, draft phases, tool
names and error codes are typed constants in `src/core/vocab.ts`; a test reads the Python files and
fails if they differ.

| Command | What it does |
|---|---|
| `make web-install` | `npm ci` in `apps/web` |
| `make web-api` | Write `src/api/schema.gen.ts` from Core's OpenAPI (needs the Python dependencies) |
| `make web-lint` | ESLint, Prettier check and `tsc` (runs `web-api` first) |
| `make web-test` | Vitest |
| `make web-build` | Type-check and build to `apps/web/dist` (runs `web-api` first) |

Run it against the real Core (read routes and event stream) with the fake voice server:

```bash
make db-up migrate reset-demo
export DATABASE_URL=postgresql+psycopg://fieldsure:fieldsure@localhost:5432/fieldsure
export JWT_SIGNING_KEY=dev-only-change-me-dev-only-change-me   # from .env.example
uvicorn services.core.app.main:app --port 8000
cd apps/web && npm run dev:voice      # fake WS /v1/voice on port 8788
cd apps/web && npm run dev            # http://localhost:5173
```

Vite proxies `/v1/voice` to the fake voice server and the rest of `/v1` to Core (`CORE_URL`,
`VOICE_URL` override the targets). When the real socket exists, point `VOICE_URL` at Core and stop
the fake server.

Sign-in: Core has no login endpoint yet, so the header has a dev token field. The token is kept in
memory only; a reload asks again. Make one with the signing key from `.env.example`:

```bash
python -c "from services.core.app.auth import issue_token; print(issue_token('T-17', 'technician'))"
```

Use `T-17` (technician), `M-03` (manager) or `O-01` (ops). The demo login will come from Core later.

The event stream is read with `fetch` and an `Authorization` header (never `EventSource`, never a
token in a URL). On a `resync` event or a dropped connection the screens reload their state.

Microphone: the browser asks for permission on "Start talking" and needs HTTPS or `localhost`.
Capture is a 16 kHz mono AudioWorklet with echo cancellation, noise suppression and automatic gain
on. Playback is a 24 kHz worklet with a 1.5 s bound. If the technician speaks while the reply plays,
the browser empties the playback queue at once and then sends `interrupt`.
