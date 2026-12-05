# FieldSure: rules for every coding agent

This file is for every coding agent: Claude Code, Codex and any other. Claude Code reads `CLAUDE.md`, which imports this file. Keep the rules here and only here, so the tools cannot drift apart.

FieldSure is a Gemini Live voice agent named Vira for commercial HVAC AMC technicians (Hinglish and Telugu-English). A technician speaks a repair request, and the system turns it into an authorised business transaction: contract coverage, repeat-repair flag, stock check, spending caps, manager approval, read-back, "haan confirm", one-transaction commit, ERP sync, voice cancel.

## Read first
Read `AGENTS.md` and `docs/HANDOVER.md`, then use `docs/INDEX.md` to open only the documents and sections your task needs. The list below is the full set, not a reading assignment.

1. `docs/HANDOVER.md`: status, decisions already made, what is missing.
2. `docs/architecture.md`: the final stack, the code layout and layer rules (section 3a), the M2 contract (section 18).
3. `docs/design.md` (flows and plan) and `docs/spec-v4.2.md` (safety model, data model, rules, tests). If documents disagree: `docs/spec-v4.2.md` wins on safety and data, `docs/architecture.md` wins on stack and implementation, `docs/design.md` wins on plan.
4. `docs/change-requests.md` (changes to frozen files and their status), `docs/runbook.md` (how to run things, measured results), `docs/milestones.md`, `docs/api.md`.

5. `docs/problem-statement.md`: the hackathon problem statement and our scorecard against it. Build to it and keep section 2 honest.

Nothing important lives only in a chat or in a tool's memory. A decision is not made until it is in `docs/`.

## Non-negotiables
1. The model proposes, the server decides. There is NO commit tool. The model never writes to the database, computes money, or approves anything.
2. Money is integer paise. Quantities are integer base units (grams, or pieces). Never floats.
3. Approvals bind to (draft_id, version, SHA-256 of the canonical draft). Any material patch bumps the version and supersedes approvals and open confirmation windows.
4. Every tool call carries `expected_version`. Stale calls return STALE_VERSION, STALE_TURN or STALE_SESSION. Never "fix up" a stale call.
5. Confirmation is server side: the server writes the read-back, the window arms only after playback ends, and one fresh "haan confirm" utterance within 30 s (or a tap) is accepted.
6. Commit is one Postgres transaction with lock order: live session (shared), work order, draft, policy, inventory (sorted by id), confirmation. A unique operation id makes retries return the same receipt.
7. ERP writes go only through the outbox (worker), carry `fieldsure_event_id`, and look up before creating.
8. No secrets in the repo. Service accounts only, no API keys. Synthetic data only.
9. Enterprise Auth and Segregation of Duties: no open self-signup. Accounts are Ops-invited (`status=invited|active|disabled`) and verified via Google Sign-In (`auth_identities`, token verified server-side behind `services/core/platform/gcp/`), with `BOOTSTRAP_OPS_EMAILS` for initial Ops bootstrap. Roles stay strictly isolated: `ops` never views `/manager` or approves repairs, `manager` never acts as `technician` or accesses `/ops`, and `technician` never accesses `/manager` or `/ops`. Browser sessions use a short-lived in-memory access JWT plus an `HttpOnly` refresh cookie backed by `refresh_sessions`; `DEMO_LOGIN_ENABLED` is never `true` in prod.

## Ownership (stay in your folders)
| Area | Owns |
|---|---|
| Core | `services/core/domain`, `services/core/db`, `services/core/workflows`, `services/core/app`, `tests/integrity` |
| Voice | `services/core/voice`, `services/core/understanding`, `tests/voice` |
| Worker and platform | `services/worker`, `erp/`, `infra/`, `tests/erp` |
| Web and evidence | `apps/web`, `eval/` |

Frozen interfaces (change only with the owner's approval, never silently): `services/core/db/schema.sql`, `services/core/domain/contracts.py`, `services/core/domain/events.py`, `services/worker/erp/base.py`, `docs/api.md`. If you need a change, stop and write what and why in `docs/change-requests.md`.

## Code layout and rules
Details and the folder map are in `docs/architecture.md` section 3a. The rules are checked by tests; do not weaken a test to make code pass.
1. Dependencies point down: `app` calls `workflows`, which use `db` and `domain`. `domain` imports no database, web or Google code (`tests/unit/test_architecture.py`).
2. No bare SQL. Queries are SQLAlchemy Core against `services/core/db/tables.py`; raw SQL only in migrations and the seed's TRUNCATE (`tests/unit/test_no_bare_sql.py`).
3. REST routes are thin. A change to a draft goes through a tool, never through a free-form REST write. Routes and `docs/api.md` stay equal (`tests/unit/test_routes_match_api_doc.py`).
4. Statuses and roles are enums in `services/core/domain/vocab.py`, not loose strings.
5. Every rejection is a `ToolError` with a code from `ErrorCode`.
6. Reuse what exists. Do not write a second copy of a helper, a fixture or a type.

## Portability (we deploy on Google Cloud now, but may move)
1. All cloud SDK calls live in `services/*/platform/gcp/` behind interfaces (job queue, secrets, auth identity, telemetry). Domain, rules and commit code never import Google libraries. Gemini sits behind the model adapter.
2. Config and secrets come only from environment variables. The platform injects them.
3. Images build and run with `docker compose` alone. Database access uses a plain `DATABASE_URL`.
4. Everything cloud-specific lives under `infra/gcp/`. Another cloud means adding `infra/<cloud>/`, not changing app code.

## Setup and commands
- Python 3.12 or newer: `python3 -m venv .venv && .venv/bin/pip install -e ".[dev]"`. The `.venv` folder is ignored by git.
- Postgres for the real-database tests: `make db-up` (Docker). Without Docker, run any Postgres 16 and set `FIELDSURE_TEST_PG_ADMIN_URL=postgresql+psycopg://USER@HOST:PORT/postgres`; each test module creates and drops its own database.
- `make test` (no database), `make test-integrity` (real Postgres), `make lint` (ruff and mypy), `make migrate`, `make reset-demo`, `make dev` (compose stack).
- Web: Node 20 or newer, then `make web-install`, `make web-lint`, `make web-test`, `make web-build`.
- Unit tests never need Google credentials, Gemini or ERPNext. Real Gemini runs use Application Default Credentials, never an API key.
- `make deploy-staging` and `make promote` change cloud resources: never run them without the owner.

## Working rules
- Small commits, one concern each. Run `make lint` and the tests before saying done.
- Unit tests never call Gemini or ERPNext; use fakes. Save-path tests run on real Postgres.
- Every business rule has a positive test and at least one negative test.
- Keep the repository clean: no build output (`build/`, `dist/`, `node_modules/`), no scratch files, no generated code committed, no commented-out code, no debug prints.
- Do not add paid cloud resources without asking. Keep within the budget in `docs/design.md` section 9. A Cloud SQL instance (`fieldsure-db`) is already running.
- Plain, human wording in docs and UI text. No marketing tone, no long dashes.

## Working in parallel with other agents
- One branch or git worktree per task. Stay in your folders.
- Shared files (`docs/change-requests.md`, `docs/runbook.md`, `Makefile`, `pyproject.toml`, `.github/workflows/ci.yml`) are append-only for other areas: add, never rewrite a section you do not own.
- The owner merges to main. Merge order: core, voice, worker, web. After each merge run the full checks.
