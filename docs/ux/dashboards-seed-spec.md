# Dashboard demo seed: specification (not code)

Date: 5 Dec 2026. Companion to `dashboards-research.md`. Synthetic data only (`AGENTS.md` rule 8). Nothing here is built or run. Do not seed staging without the owner.

## 1. What is wrong with the current seed

`services/core/db/seed.py` loads 1 client, 2 equipment units, 2 technicians, 1 manager, 1 Ops user, 3 work orders, 5 parts and one repair-history row (PT-01 on VRF-02, 19 days ago). After a reset: 0 approvals, 0 audit rows, 0 outbox rows, 0 live sessions, no phones, no manager limit. Every dashboard figure is 0 or 1.

## 2. Decision: a second, opt-in module

`seed.reset` stays as it is. About 1,100 tests, the rehearsal harness (`eval/rehearsal`) and the demo script depend on its ids (`WO-4412`, `T-17`, `M-03`, `V-17`, `DEPOT-MADHAPUR`) and stock numbers. The rich data is a separate module, `services/core/db/seed_dashboard.py`, run by a new Makefile target (`make reset-demo-rich`, local and staging only, never prod, same guard as demo login). It calls `seed.reset` first and then adds rows. It is never called by a test fixture. One integrity test runs it on a throwaway database.

## 3. How the rows are created

- **Use the real workflows**, not raw inserts for business rows: draft patch, request approval, approve, prepare confirmation, confirm and commit, cancel, complete, with a fake clock or a post-step timestamp shift. Hashes, versions, receipts, outbox rows and audit rows then match what production code writes, and the dashboards show real shapes.
- **Back-dating** is done afterwards with SQLAlchemy Core `update` on timestamp columns only (`operations.committed_at`, `approvals.decided_at`, `drafts.created_at`, `audit_log.at`, `outbox.created_at` and `synced_at`, `live_sessions.started_at` and `closed_at`, `work_order_turns.created_at`). Raw SQL stays only in migrations and the TRUNCATE (`test_no_bare_sql.py`).
- All times are relative to "now", like the existing 19-day row, so the demo is always fresh. A fixed random seed makes two runs equal.
- Ids use new ranges (`WO-45xx`, `T-3x`, `M-0x`, `CL-0x`) and never reuse the hero ids.
- Do not touch stock of `PT-01` at `DEPOT-MADHAPUR` or gas at `V-17`, or the hero script changes behaviour. Add new warehouses for the new technicians.

## 4. What to add

| Area | Rows | Why (widget) |
|---|---|---|
| People | Manager Anil (`M-04`, region Secunderabad, approval limit ₹20,000). Priya gets limit ₹50,000 and a phone. Technicians Asha `T-31`, Imran `T-33`, Kiran `T-35` split across the two managers (3 and 3 with Ravi and Suresh). Ops second user. All phones synthetic: `+91 00000 000nn`. One user `invited` (never signed in), one `disabled`. `last_login_at` spread over the last 3 days. | Profiles, team health (O11), my team (M7), manager limit (M5) |
| Clients and equipment | Three clients: Sunrise Hospital (exists), Orion Data Centre, Lakeview Mall, each "(demo)". Six to eight units across them with contracts of different coverage (one contract with a missing coverage row so R05 fires). Per-client preapproval caps differ (₹8,000, ₹25,000, ₹5,000). | Value by client (O10), score factors R05, R09 |
| Parts and stock | Add 4 parts (compressor contactor, fan motor, filter drier, R32 gas). New warehouses for each van. Stock levels with 2 rows at 0 and 2 rows below `max_qty`, the rest healthy. | Stock risk (O7) |
| Work orders | About 25 over 30 days in every state: open (3), open pool unassigned (3, one aged 26 minutes), drafting (2), awaiting approval (3, ages 1, 6 and 14 minutes), awaiting confirmation (1), authorised (6), completion review (2), completed (6), cancelled (2). | Jobs by state (O1), pool (O5), waiting (O2) |
| Repair history | 30 days of committed authorise operations, 12 to 15, with two repeat patterns: VRF-02 transducer twice (19 and 52 days ago) and one data-centre valve twice (51 and 70 days ago). Mix of covered and billed lines. | Repeat repairs (M8, O8), score R06 |
| Approvals | 20 decided approvals with latencies from 1 to 22 minutes (median about 4), 3 rejections with notes ("Use depot stock", "Need to see the job", "Over budget"), 2 superseded approvals (a correction after approval), spread over 7 days and both managers. Three still waiting, one of them High score (repeat plus over limit). | Median time (M4), decided today (M3), history (M9), queue |
| Cancellations | 3 cancellations in 7 days (customer declined), one partial, with the manager FYI rows and a credit note. | Cancellations (O9, M10) |
| ERP outbox | About 40 rows: most SYNCED with lag 1 to 40 seconds, 2 PENDING (oldest 3 minutes), 1 FAILED with `last_error` and 5 attempts. Fake adapter only; do not point to a live ERP. | ERP sync (O3) |
| Voice sessions | 30 `live_sessions` over 3 days, 4 open now, 5 with epoch above 1, durations 2 to 25 minutes. | Voice health (O4), technicians now (O6) |
| Turns | 3 to 6 saved turns for each of 6 recent work orders in en, hi-en and te-en wording, including one "Ruko, valve theek hai, sirf sensor". | Timeline (D5) |
| Audit | Comes from the workflows. Add 4 `stress.run` rows if the owner approves storing stress results (O13). | Audit trail (O12), safety checks (O13) |
| Usage meter | Leave empty. `usage_meter` is not written by any code, so seeding it would show a made-up cost. | O14 stays "Not measured" |

## 5. Acceptance list

1. After `make reset-demo-rich`, `GET /v1/dashboard` for Priya shows: waiting 3, oldest about 14 minutes, decided today above 0, a median between 2 and 8 minutes, a limit of ₹50,000, three technicians in the team, one repeat pattern.
2. For Ops: jobs by state sums to the work order count; ERP shows 2 pending and 1 failed; voice shows 4 open; stock risk lists at least 2 rows; open pool shows 3 with the oldest near 26 minutes.
3. Anil sees only his three technicians' requests. Priya sees none of his.
4. Every profile field in `dashboards-research.md` section 2.1 has a value for at least one user of that role, and at least one field is empty so "Not added" shows.
5. The hero script still passes on the rich database: WO-4412 with Ravi, gas 2.5 kg, PT-01 repeat flagged at 19 days, `eval/rehearsal` on a local run.
6. Running the module twice gives the same row counts. `seed.reset` alone is unchanged (the existing test suite is the check).
7. Not run against staging. Staging use needs the owner and `make seed-staging` style approval; document the target in `docs/runbook.md` when built.
8. All client names end with "(demo)" and no real person, phone or email appears. Emails use `@coolserv.demo`.
