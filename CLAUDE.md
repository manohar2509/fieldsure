# FieldSure: rules for every agent

FieldSure is a Gemini Live voice agent for commercial HVAC AMC technicians (Hinglish and Telugu-English). A technician speaks a repair request, and the system turns it into an authorised business transaction: contract coverage, repeat-repair flag, stock check, spending caps, manager approval, read-back, "haan confirm", one-transaction commit, ERP sync, voice cancel.

Read `docs/HANDOVER.md` first (status, decisions, what is missing). Then read: `docs/design.md` (architecture, flows, plan) and `docs/spec-v4.2.md` (safety model, data model, tools, tests). If they disagree, the spec wins on safety and data, design.md wins on structure and plan.

## Non-negotiables
1. The model proposes, the server decides. There is NO commit tool. The model never writes to the database, computes money, or approves anything.
2. Money is integer paise. Quantities are integer base units (grams, or pieces). Never floats.
3. Approvals bind to (draft_id, version, SHA-256 of the canonical draft). Any material patch bumps the version and supersedes approvals and open confirmation windows.
4. Every tool call carries `expected_version`. Stale calls return STALE_VERSION, STALE_TURN or STALE_SESSION. Never "fix up" a stale call.
5. Confirmation is server side: the server writes the read-back, the window arms only after playback ends, and one fresh "haan confirm" utterance within 30 s (or a tap) is accepted.
6. Commit is one Postgres transaction with lock order: work order, draft, policy, inventory (sorted by id), confirmation. A unique operation id makes retries return the same receipt.
7. ERP writes go only through the outbox (worker), carry `fieldsure_event_id`, and look up before creating.
8. No secrets in the repo. Service accounts only, no API keys. Synthetic data only.

## Ownership (stay in your folders)
| Agent | Owns |
|---|---|
| Core | `services/core/domain`, `services/core/db`, `services/core/workflows`, `tests/integrity` |
| Voice | `services/core/voice`, `services/core/understanding`, `tests/voice` |
| Worker and platform | `services/worker`, `erp/`, `infra/`, `tests/erp` |
| Web and evidence | `apps/web`, `eval/` |

Frozen interfaces (change only with the owner's approval, never silently): `services/core/db/schema.sql`, `services/core/domain/contracts.py`, `services/core/domain/events.py`, `services/worker/erp/base.py`, `docs/api.md`. If you need a change, stop and write down what and why.

## Portability (we deploy on Google Cloud now, but may move)
1. All cloud SDK calls live in `services/*/platform/gcp/` behind interfaces (job queue, secrets, auth identity, telemetry). Domain, rules and commit code never import Google libraries. Gemini sits behind the model adapter.
2. Config and secrets come only from environment variables. The platform injects them.
3. Images build and run with `docker compose` alone. Database access uses a plain `DATABASE_URL`.
4. Everything cloud-specific lives under `infra/gcp/`. Another cloud means adding `infra/<cloud>/`, not changing app code.

## Working rules
- Small commits, one concern each. Run `make test` before saying done.
- Unit tests never call Gemini or ERPNext; use fakes. Save-path tests run on real Postgres (`make test-integrity`).
- Every business rule has a positive test and at least one negative test.
- Do not add paid cloud resources without asking. Keep within the budget in `docs/design.md` section 9.
- Plain, human wording in docs and UI text. No marketing tone.

## Commands
`make dev` (compose stack), `make test`, `make test-integrity`, `make lint`, `make deploy-staging`, `make promote`, `make reset-demo`.
