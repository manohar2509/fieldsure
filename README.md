# FieldSure

FieldSure is a voice-driven transaction system for commercial HVAC AMC technicians, built on Gemini Live and Google ADK. A technician speaks a repair request in English, Hinglish, or Telugu-English. The model proposes changes, and the server decides every price, rule, approval, confirmation, and commit in Postgres before syncing to ERPNext.

Team Vaani. Build with Google Gemini, Track 2 (Voice-Driven Agentic Workflow).

## Key Capabilities

- **Server-authoritative voice transactions:** No commit tool exists for the model. Every draft patch is version-fenced (`expected_version`), priced in integer paise by the server, and bound to a canonical `SHA-256` hash.
- **Rules & safety:** Contract coverage (`R04`/`R05`), repeat-repair detection (`R06`), multi-source stock planning across van, depot, and procurement (`R07`/`R12`), technician and client caps (`R08`/`R09`), revision-bound manager approvals, server-written read-back, `"haan confirm"` / tap confirmation, and single-transaction Postgres commit.
- **Enterprise job flow (S1 to S6):**
  - **S1 / S1b / S1c / S1d:** ERPNext Sales Order and Maintenance Visit linking, procurement requests, depot-to-van pickup transfers, and split-source portions.
  - **S2 / S6:** Job detail fields (symptom, site, visit window, SLA) and per-job internal/customer timelines.
  - **S3:** Labour and service lines (`hr`, `visit`) priced from an editable rate card (`rate_cards`, `rate_card_rates`) and billed as service items on the Sales Invoice.
  - **S4:** Service report with work notes, before/after photos, customer sign-off, and tokenized customer links.
  - **S5:** Finance-reviewed or auto-submitted Sales Invoices with whole-invoice GST, client GSTIN, and ERP payment status read-back.
  - **M3 / M4:** Partial and full cancellation with ERP compensation, completion, and credit notes.
- **Role-isolated web app (`/tech`, `/manager`, `/ops`):** Google Sign-In + Ops invitations, open-pool job dispatch, manager approval queue, and Ops Insights.

## Run Locally

```bash
cp .env.example .env
make db-up && make migrate && make reset-demo
.venv/bin/uvicorn services.core.app.main:app --port 8000
make web-install && cd apps/web && npm run dev
```

## Verification

```bash
make lint            # ruff + mypy
make test            # Python unit and voice tests (no DB required)
make test-integrity  # Real Postgres integrity and migration tests
make web-lint        # OpenAPI schema gen, eslint, prettier, tsc
make web-test        # Vitest suite
make web-build       # Production Vite bundle
```

## Documentation

Start with [`docs/HANDOVER.md`](docs/HANDOVER.md) and [`docs/INDEX.md`](docs/INDEX.md):

- [`docs/architecture.md`](docs/architecture.md): stack, layer boundaries, and M2 contract.
- [`docs/spec-v4.2.md`](docs/spec-v4.2.md): safety model, rules `R01` to `R12`, and data model.
- [`docs/enterprise-job-flow-design.md`](docs/enterprise-job-flow-design.md): S1 to S6 enterprise job flow design.
- [`docs/api.md`](docs/api.md): REST and WebSocket endpoints.
- [`docs/runbook.md`](docs/runbook.md): local setup, staging deploys, and live ERPNext gate.

## Repository Layout

- `services/core`: FastAPI app, domain rules, Postgres/Alembic, workflows, and Gemini Live / ADK voice gateway.
- `services/worker`: Cloud Tasks / Scheduler outbox worker, ERPNext & fake adapters, and invoice reconciler.
- `apps/web`: React + Vite web app for Technician, Manager, Ops, and customer service report views.
- `erp/`: ERPNext live acceptance gate (`erp/live_gate.py`).
- `eval/`: Voice accuracy, context diet, and synthesized-audio rehearsal harnesses.
- `infra/`: Cloud Build, Cloud Run, and GCP setup scripts.
