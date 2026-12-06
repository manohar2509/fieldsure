# S3 handover: labour and service lines

Status (6 Dec 2026): built on branch `s3-labour-lines` under CR42 (`0015_labour_lines.py`). Provisional rate card values, non-billable travel time and half-up paise rounding approved by the owner for initial release.

## Goal
A technician can add labour or a service call to a job. The server prices it from a rate card in integer paise, reads it back in plain words, and the technician confirms it like a part. It then flows to the ERP invoice. The model never prices anything (`docs/enterprise-job-flow-design.md` section 2, point 2).

## Read first
`AGENTS.md`, `docs/HANDOVER.md`, `docs/INDEX.md`, then `docs/enterprise-job-flow-design.md` sections 1 to 4 and 9, `docs/spec-v4.2.md` (rules and data model), `docs/architecture.md` section 3a, `docs/change-requests.md` (the newest requests, for the format), `docs/api.md`.

## Start from
Start after the slices S1d (split sources), S4 (service report) and S5 (invoice and GST) are merged. S3 changes the same contract, confirm and read-back and invoice files as S1d and S5, so starting before they merge means redoing work. Cut the branch from main after those merges.

## Decisions already made (provisional until the owner sets real values)
- Default rate card. Propose per-hour and per-visit rates by service type, kept in a table the owner edits, not in code. Rounding: round each line to whole paise once, half up, and write the rule in the change request and in tests.
- Rates apply per contract tier and per client when a client rate exists; otherwise the default.
- Coverage: a line covered by the AMC contract has a customer charge of zero but still has a cost value for reporting. Reuse the existing coverage rule; do not write a second one.
- GST follows S5 (a separate tax line on the invoice). Do not duplicate tax logic.

## What to build
1. Change request (next free number in `docs/change-requests.md`) for the frozen files you touch: `contracts.py`, `events.py`, `schema.sql` (new migration, next free number, final at merge time), `docs/api.md`. Mark it approved by the owner only if the owner says so in chat.
2. A new draft line kind for labour or service (hours or visits, integer units), priced by the server. The line is part of the canonical draft, so the approval hash, version bump, caps, repeat-repair flag and manager approval cover it like any other line.
3. A rate card table and a pricing function in `services/core/domain/` (pure, no database imports) with positive and negative tests, including rounding and coverage.
4. The server-written read-back for labour lines in en, hi-en and te-en (`apps/web/src/core/copy.ts`, `copyNative.ts`, and the voice wording in `services/core/voice`).
5. Voice tool: the model may propose hours or a visit count; it never states a price. No commit tool is added.
6. ERP: the labour line goes on the Sales Invoice as a service Item through the outbox, with lookup before create and `fieldsure_event_id`. Check the adapter in `services/worker/erp/erpnext.py` and the fake adapter. Extend the live gate (`erp/live_gate.py`) as a dry run only.
7. Web: Tech job screen (add labour, see the price), Manager approval card and Ops job detail show labour lines and totals.
8. Docs: design doc new section, runbook append, a row in `docs/transaction-flow.md`, one line in `docs/HANDOVER.md`.

## Rules to keep
Money is integer paise, quantities integer units, no floats. Every tool call carries `expected_version`. Commit is one Postgres transaction with the existing lock order. No bare SQL. Statuses and roles are enums in `vocab.py`. Every rejection is a `ToolError` with an `ErrorCode`. Every rule has a positive and a negative test; save-path tests run on real Postgres.

## Done means
`make lint`, `make test`, `make test-integrity` and `make web-test` pass; small commits; pushed on its own branch; not merged by the agent. The report says what was not verified (nothing runs against the real ERP or live Gemini without the owner) and what the owner must decide (rate card values, rounding).

## Open owner decisions
- Rate card values: owner confirmed keeping the provisional nearby rates (`LAB-DIAGNOSTIC` ₹800/visit, `LAB-REPAIR-HR` ₹600/hr, `LAB-PM-VISIT` ₹1,200/visit) for now; Ops can edit them via `rate_cards` / `POST /v1/admin/rate-cards/{service_id}` later.
- Travel time: non-billable for now (approved 6 Dec 2026).
- Rounding rule: round each line once to whole paise, half up (approved 6 Dec 2026).
