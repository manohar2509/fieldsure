# Data and analytics from English text: a minimal, privacy-safe design

Status: design and change request draft only. Nothing here touches `schema.sql` or any other frozen file. The SQL in section 3 was created and queried on an empty, fully migrated Postgres 17 database (migrations 0001 to 0007) to check names and syntax. It was **not** run against real data, so row logic is untested.

## 1. The idea, and the finding that changes it

The idea: store an English-normalised transcript plus structured events, then build analytics on top.

What the repo already has, so what the transcript is actually needed for:

| Question | Where the answer already lives | Needs a transcript? |
|---|---|---|
| Repeat repairs | `operations`, `operation_lines`, `work_orders.serial_no`; rule R06 already computes it per draft | No |
| Parts demand | `operation_lines` (part, warehouse, qty, date) | No |
| Approval latency | `audit_log` `approval.requested` and `approvals.decided_at` | No |
| Technician time on a job | `draft_versions.created_at` to `operations.committed_at` | No |
| Cost and coverage | `operation_lines.billable`, `unit_price_paise`, `completions.discrepancy`, `credit_notes` | No |
| Contract coverage | draft line `coverage` in the draft body and receipt | No |
| ERP lag and failures | `outbox.created_at`, `synced_at`, `attempts`, `last_error` | No |
| Why the technician wanted the part, root cause, recurring wording | only in speech | **Yes** |
| Where voice struggles (clarifications, mishearings, language mix) | `work_order_turns` (raw text) and tool errors | Yes |

So the structured events carry almost every number. The English transcript is for the free-text part: root causes, repeated complaint wording, and voice quality. That makes the cheap version small.

Facts about what is stored today:
- `work_order_turns` (migration 0007) keeps finished input and output transcripts per work order, in the **language spoken** (Hindi, Telugu or English as Gemini transcribed it), fail open, no retention rule, deleted only if the work order is deleted. It is not English-normalised.
- `audit_log` is append only in practice but has no retention or export, and is written by a handful of workflows (`approval.requested`, `approval.decided`, `commit.done`, cancellation, completion).
- `usage_meter` exists but **nothing writes it**. The reducer sums tokens in memory only. So cost per workflow is unmeasured.
- `part_embeddings` exists as a table; no code uses it. The embedding suggestions in the design are not built.

## 2. Minimal design

**Principle:** analytics reads views over existing tables. The only new stored thing is one column for the English text of a turn, filled off the hot path.

1. **Structured analytics, no new tables.** A read-only `analytics` schema of views (section 3). A BI tool or the Ops screen reads only these views, through a separate database role with `SELECT` on `analytics.*` and nothing else.
2. **English text, one column.** Add `text_en text` and `redacted boolean` to `work_order_turns` (draft in section 4). A worker task fills it in batches with Gemini Flash: translate to English, replace phone numbers, emails, and names that match `users` or `clients` with tokens. It runs after the call, so it adds no voice latency and no Live cost. Failure leaves `text_en` null and costs nothing else.
3. **Free text analytics only from `text_en`.** Root-cause grouping and complaint wording read `text_en`, never the raw turn.

### Privacy rules (the part a buyer's lawyer will ask about)

| Rule | How |
|---|---|
| Analytics never sees a user id | `tech_key` is a salted hash, salt in an environment variable (`fieldsure.analytics_salt`), rotated on request. Email, phone and name are not in any view. |
| Per technician time is sensitive | Workplace monitoring has legal weight. Expose technician level figures only to the technician's own manager, and show team level (cohort of 5 or more) by default. Say so in the pitch before someone asks. |
| Raw speech is not retained for analytics | Analytics uses `text_en` after redaction. Raw `text` keeps a short retention (proposal: 30 days) and is then nulled, not the row. Audio is never stored (confirm: the voice path relays PCM; no audio table exists). |
| Structured events keep longer | 7 years is a common finance retention; make it a setting, not a constant. |
| Purpose limit | Documented list of what is computed: the seven views below. A new metric is a new view and a doc change. |
| Synthetic data only today | Nothing here changes AGENTS.md rule 8. |
| Region | Cloud SQL and Gemini calls stay in `asia-south1` where the model allows (Gemini Flash goes through the `global` location per `architecture.md` section 9: check before claiming residency). |

## 3. Draft views (compile-tested, row logic untested)

Technician key, parts demand, repeat repairs, approval latency, coverage split, ERP lag and authorise cycle time. Cost leakage in the strict sense (parts consumed but not billed) needs completion data and is roadmap.

```sql
-- Draft analytics views. Read only, no new tables, no PII columns.
-- Technician ids are replaced by a salted hash so a BI tool never sees a user id.
CREATE SCHEMA IF NOT EXISTS analytics;

CREATE VIEW analytics.operations_fact AS
SELECT o.id AS operation_id,
       o.kind,
       d.work_order_id,
       w.client_id,
       w.serial_no,
       e.contract_id,
       left(encode(sha256((w.assigned_to || current_setting('fieldsure.analytics_salt', true))::bytea), 'hex'), 12) AS tech_key,
       o.committed_at,
       COALESCE((SELECT sum(l.qty * l.unit_price_paise) FROM operation_lines l
                 WHERE l.operation_id = o.id AND l.billable), 0) AS billable_paise
FROM operations o
JOIN drafts d ON d.id = o.draft_id
JOIN work_orders w ON w.id = d.work_order_id
JOIN equipment e ON e.serial_no = w.serial_no;

CREATE VIEW analytics.parts_demand_daily AS
SELECT date_trunc('day', o.committed_at)::date AS day,
       l.part_id,
       wh.kind AS source_kind,
       sum(l.qty) AS qty,
       count(DISTINCT o.id) AS operations
FROM operations o
JOIN operation_lines l ON l.operation_id = o.id
JOIN warehouses wh ON wh.id = l.warehouse_id
WHERE o.kind = 'authorise'
GROUP BY 1, 2, 3;

CREATE VIEW analytics.repeat_repairs AS
SELECT f.serial_no, l.part_id, count(*) AS times_authorised,
       min(f.committed_at) AS first_at, max(f.committed_at) AS last_at,
       max(f.committed_at)::date - min(f.committed_at)::date AS span_days
FROM analytics.operations_fact f
JOIN operation_lines l ON l.operation_id = f.operation_id
WHERE f.kind = 'authorise'
GROUP BY f.serial_no, l.part_id
HAVING count(*) > 1;

CREATE VIEW analytics.approval_latency AS
SELECT a.draft_id, a.version, a.decision,
       r.at AS requested_at, a.decided_at,
       extract(epoch FROM a.decided_at - r.at) AS wait_seconds
FROM approvals a
JOIN LATERAL (SELECT min(at) AS at FROM audit_log
              WHERE action = 'approval.requested'
                AND detail->>'draft_id' = a.draft_id::text
                AND (detail->>'version')::int = a.version) r ON r.at IS NOT NULL;

CREATE VIEW analytics.coverage_split AS
SELECT date_trunc('month', f.committed_at)::date AS month, f.client_id,
       sum(l.qty * l.unit_price_paise) FILTER (WHERE l.billable) AS billed_paise,
       sum(l.qty * l.unit_price_paise) FILTER (WHERE NOT l.billable) AS covered_paise
FROM analytics.operations_fact f
JOIN operation_lines l ON l.operation_id = f.operation_id
WHERE f.kind = 'authorise'
GROUP BY 1, 2;

CREATE VIEW analytics.erp_sync_lag AS
SELECT event_id, work_order_id, kind, status, attempts,
       extract(epoch FROM synced_at - created_at) AS lag_seconds
FROM outbox;

CREATE VIEW analytics.authorise_cycle AS
SELECT d.work_order_id,
       min(dv.created_at) AS first_draft_at,
       max(o.committed_at) AS committed_at,
       extract(epoch FROM max(o.committed_at) - min(dv.created_at)) AS cycle_seconds,
       max(d.version) AS versions
FROM drafts d
JOIN draft_versions dv ON dv.draft_id = d.id
JOIN operations o ON o.draft_id = d.id
WHERE d.kind = 'authorise'
GROUP BY d.work_order_id;
```

Notes on the views:
- `operations_fact.tech_key` is null when the salt setting is missing (a null salt makes the whole hash input null), so the view fails closed. Set `fieldsure.analytics_salt` on the analytics role (`ALTER ROLE analytics_ro SET fieldsure.analytics_salt = '...'`) from the secret store. Never commit the salt.
- `repeat_repairs` mirrors rule R06 but without the 90 day cut. A 90 day filter is a one-line `WHERE`.
- `parts_demand_daily` counts `authorise` operations only. Cancellations (kind `cancel`, ledger tables from migration 0004) should be subtracted for a net figure. That is a small follow-up, not done here.
- `approval_latency` joins on the `approval.requested` audit row, which exists today (`workflows/status.py` reads it). A draft whose request row is missing is dropped by the inner join.

## 4. Change request draft (not filed, not applied)

To go into `docs/change-requests.md` only if the owner approves. Frozen file affected: `services/core/db/schema.sql` (a new migration `0008_analytics.py` is the vehicle, as for 0004 to 0007).

> **CR draft A. Analytics schema and English turn text.**
> What: (1) create schema `analytics` with the seven views above; (2) `ALTER TABLE work_order_turns ADD COLUMN text_en text, ADD COLUMN redacted boolean NOT NULL DEFAULT false`; (3) a `analytics_ro` role with `USAGE` on schema `analytics` and `SELECT` on its views.
> Why: repeat repairs, parts demand, approval latency and coverage reporting for managers and Ops, without exposing raw speech or user identities.
> Risk: low. Views are read only. The column is additive and nullable. Rollback drops the schema and the two columns.
> Not included: any change to commit, draft or approval tables.

> **CR draft B (later). Retention job.** A worker task nulls `work_order_turns.text` older than N days and deletes nothing else. Needs an owner decision on N.

## 5. Cheap before the deadline, and roadmap

| Item | Effort | Verdict |
|---|---|---|
| The seven views and the read-only role | half a day, Core | **Cheap.** Compile-tested already. |
| One Ops page that shows three of them (repeat repairs, approval latency, parts demand) | about a day, Web | **Cheap, and the best demo of "data".** Read through a Core route over the views (a new route needs a `docs/api.md` change request). |
| `text_en` with redaction | one to two days, Worker | Medium. Only worth it if a screen uses it. |
| Write `usage_meter` from the reducer's token sums | half a day, Voice and Core | **Cheap and valuable.** It unlocks "cost per workflow", a spec scorecard metric that is empty today. |
| Root-cause clustering with Gemini over `text_en` | days | Roadmap slide. |
| Cross-customer benchmarks, predictive stock, technician coaching | weeks, and a data agreement | Roadmap slide, and say plainly it needs real data volume. |

Measured numbers for any of this: none. With synthetic data the charts show the seed, so label them as such.
