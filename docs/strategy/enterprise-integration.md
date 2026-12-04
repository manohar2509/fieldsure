# Enterprise integration

Written 4 Dec 2026 against `origin/main` at `6367d4e`. Three labels are used for every item: **exists** (in code and tested), **small add** (a day or less, inside one owner area, no frozen file or with a short change request), **roadmap** (a slide, and honest about the work). Frozen files are named when an item would touch them; none is edited here.

## 1. How an enterprise plugs in, in one picture

```
Identity     Google Sign-In today ──► IdentityVerifier seam ──► OIDC or SAML later
Work in      Ops screen or REST    ──► work orders (dispatch)   ──► webhook or API in later
Work out     outbox row per commit ──► worker ──► ErpAdapter ──► ERPNext today, SAP, Oracle, Dynamics later
Events out   SSE and audit_log     ──► webhook relay or export ──► SIEM, BI
Data         one Postgres per deployment (single tenant)
```

The integration surface is already narrow: **one outbox payload (schema version 1)**, **one adapter interface**, **one identity interface**, **one event vocabulary**. A buyer's IT team integrates against four contracts, not against the voice code.

## 2. ERP adapters (ERPNext, SAP, Oracle, Dynamics)

### What exists

- `services/worker/erp/base.py` (frozen) defines `ErpAdapter`: `get_stock`, `reserve`, `release`, `release_quantity`, `create_quotation`, `amend_quotation`, `upsert_visit`, `issue_stock`, `create_invoice`, `create_credit_note`, `find_by_event_id`. Errors are `ErpRejected` (not retryable) and `ErpUnavailable` (retryable).
- `ErpNextAdapter` (REST over `httpx`) and `FakeErpAdapter`, chosen by `ERP_MODE` in `erp/factory.py`. Configuration is environment variables: base URL, key, secret, warehouse map, reservation bindings.
- The outbox payload is complete. The worker never reads Core tables (`architecture.md` 18.5): part id, warehouse id, quantity in base units, rate in paise, coverage, billable flag, approval, confirmation channel, work order, client, serial number, contract.
- The contract with every ERP: each write carries `event_id`; the adapter looks up by it first and returns the existing record. ERPNext stores it in the custom field `fieldsure_event_id` (and `fieldsure_last_event_id` for amendments).
- Ordering: rows of one work order go in `seq` order; a failed predecessor blocks successors.

### What an adapter for SAP, Oracle or Dynamics needs

| Interface method | What the ERP must offer | Typical difficulty |
|---|---|---|
| `get_stock` | Read available and reserved quantity by part and warehouse | Easy. Read APIs exist everywhere. |
| `reserve`, `release`, `release_quantity` | A stock reservation or a soft allocation, cancellable and reducible | Medium. SAP and Dynamics have reservation objects; semantics differ (reserve to sales order versus to cost centre). |
| `create_quotation`, `amend_quotation` | A quote or estimate document that can be revised | Medium. Often a sales quotation or service estimate. |
| `upsert_visit` | A service order, maintenance order or work order activity | Medium to hard. Service modules are separately licensed and differ most between vendors. |
| `issue_stock`, `create_invoice`, `create_credit_note` | Goods issue, billing document, credit memo | Hard in practice (taxes, GST, numbering, posting periods), though simple in concept. |
| `find_by_event_id` | A searchable external reference field | Needs a custom field or an external key on each document type. The one hard requirement for idempotency. |

Cost of a new adapter: the interface is 11 methods, the tests in `tests/erp/` define behaviour (fake and ERPNext adapter tests are the template), so a first adapter against a sandbox is about **one to two weeks** of work for someone who knows that ERP. This is an estimate, not a measurement.

### Small adds

- **Generic webhook adapter** (`ERP_MODE=webhook`): POST the outbox payload to a customer URL with an HMAC signature, treat the customer's 2xx plus a returned reference as success, and dedupe by `event_id` on their side. Fits the same interface: `reserve`, `create_quotation` and `upsert_visit` would be one call each. It gives integration to any system that can receive a webhook (middleware, iPaaS, Power Automate) without writing a vendor adapter. **Small add, Worker.** Does not touch `base.py` if it maps onto the existing methods; a single "send whole operation" method would be a change request against `base.py`.
- **CSV or JSON export of outbox payloads** for a customer who will load them by hand. **Small add, Worker or Core.**

### Honest status

Live ERPNext acceptance (including the M3 marker field and permissions) is **not run**. The procurement source is carried as `reserve: false` and has no purchase request (`architecture.md` 18.8 Q1). Both appear in `HANDOVER.md`. A buyer's first question will be about one of them.

## 3. Identity and SSO

### What exists

- Ops-invited accounts, no self signup, Google ID token verified server side behind `IdentityVerifier` (`services/core/platform/auth.py`), implementation in `platform/gcp/google_auth.py`. Account matched by lower-cased email, bound by `google_sub`.
- `organizations.allowed_domains` exists as a column and is not used by any code path I found (grep of `services/`). It is a ready place for "only people at this domain".
- Roles are strict (`technician`, `manager`, `ops`) with segregation of duties tested. Access token 15 minutes in memory, refresh cookie `HttpOnly`, hashed in `refresh_sessions`, revoked when a user is disabled.

### Small adds (Core)

- **OIDC for other providers** (Microsoft Entra, Okta): a second `IdentityVerifier` implementation that checks issuer, audience and signature from the provider's JWKS. Because the app takes an ID token from the browser, this is the same flow as Google. The one schema blocker: `auth_identities.provider` has `CHECK (provider IN ('google', 'demo'))`, so a new provider needs a migration (a new migration file, not a change to `schema.sql`'s baseline, as in 0005). **About one to two days plus a sandbox tenant.**
- **Domain allow list** from `organizations.allowed_domains`, so a sign-in with an unlisted domain is refused before the invite lookup. Few hours.

### Roadmap

- **SAML 2.0.** Needs a SAML library, metadata exchange, certificate rotation, and a redirect flow the current SPA token exchange does not have. A SAML-to-OIDC broker (Cloud Identity Platform or Keycloak in front) is the cheap route: FieldSure keeps taking OIDC tokens. Do not build SAML in the app.
- **SCIM provisioning** (customer's directory creates and disables users). Today Ops invite by hand. The disable path already revokes sessions, so SCIM is a thin API over it.
- **Group to role mapping** from the IdP. Today the role is set by Ops at invite and is never taken from a token claim, which is the safer default; keep it unless a customer insists.

## 4. Webhooks and event export

### What exists

- A defined event vocabulary in `domain/events.py` (frozen): `draft.patched`, `rules.evaluated`, `approval.*`, `confirmation.window`, `commit.done`, `commit.rejected`, `erp.sync`, `cancellation.fyi`, `work_order.assigned` and others. Payloads are short ids and strings (under 7,500 bytes).
- Delivery today is SSE to screens (`GET /v1/events`), authorised per event. There is no outbound webhook.
- `audit_log` holds approvals and commits with correlation id, actor, action and detail JSON.

### Small add (Worker): outbound webhooks from the outbox

Do not invent a second delivery system. The outbox already has ordering, retries, status and idempotency keys. A second consumer of the same rows that posts the payload (or a thin projection of it) to subscriber URLs gets all of that:

- Table `webhook_subscriptions` (url, secret reference, event kinds, status) as a migration; signed with HMAC-SHA256 over the body; `event_id` in a header so the receiver dedupes.
- Same retry and backoff as ERP delivery; a failing subscriber must **never** block ERP delivery, so deliveries are tracked per subscriber, not by editing outbox status.
- Scope for the first version: `commit.done` equivalents only (authorise, cancel, complete, credit note). That is the business-relevant set.
- Effort: about two days. Touches `schema.sql` through a new migration, so it needs a change request.

### Small add (Core): audit export

`GET /v1/admin/audit?from=&to=` (Ops only) returning `audit_log` as JSON lines or CSV. Needs an entry in `docs/api.md` (frozen, change request) and a test that routes equal the doc. About half a day. Pair it with a hash chain column later if a customer asks for tamper evidence (roadmap).

### Roadmap

- Pub/Sub or Kafka sink for the event stream.
- Event replay by cursor.

## 5. API keys and service accounts

### What exists

- Humans only: JWT roles. No API key concept for external systems, by design (AGENTS.md rule 8: service accounts only, no API keys in the repo).
- GCP service accounts separate Core, worker and the Cloud Tasks invoker. The worker accepts only Cloud Tasks OIDC tokens.

### Small add (Core)

- **Machine identity for the customer's systems:** a service role (for example `integration`) with a narrow scope (`POST /v1/admin/work-orders` and read of receipts), authenticated by a short-lived OIDC token from the customer's workload identity or by a hashed, rotating client secret in a table (like `refresh_sessions`). Reuses the idempotent work order creation already built (`idempotency_key`). This lets an enterprise's dispatch system push work orders instead of an Ops user typing them. **About two days; a new role touches `vocab.py` and the role checks everywhere, so it needs care and a change request for `docs/api.md`.**

### Roadmap

- Customer-managed keys, rate limits per client, scoped tokens with expiry.

## 6. Multi-tenant boundaries and data residency

### What exists

- **Single tenant per deployment, by decision** (change request 6). `users.org_id` and `organizations` exist (migration 0005); no other table has a tenant column. The T23 cross-tenant test was dropped. This should be said plainly: it is a deliberate scope decision, not a hidden gap.
- Region: Cloud Run, Cloud SQL and Agent Engine Sessions in `asia-south1`. Gemini Live runs in `asia-south1` per the architecture doc; Gemini Flash goes through the `global` location (`architecture.md` 9), so a residency claim must exclude it or the report generation must move.
- Portability: no cloud SDK outside `platform/gcp/`, `DATABASE_URL` only, everything in `docker compose` (AGENTS.md portability rules). Another region or cloud is a new `infra/<cloud>/`.

### The pitch answer

"One deployment per customer organisation. Their data sits in one database in their chosen region. That is also the strongest isolation we can offer: no shared tables, no row-level mistakes." This holds for tens of customers. It becomes expensive at hundreds, because each needs its own Cloud SQL and services.

### Roadmap (do not build before a customer pays for it)

- Shared multi-tenant: a tenant column on every table, composite keys, Postgres row-level security, per-tenant ERP bindings and secrets, tenant in every event and JWT, a rebuilt T23. This is weeks of work and touches the frozen schema. Cheaper intermediate step: a **tenant-per-schema or per-database** layout behind one control plane.
- Per-tenant data residency flag and per-tenant encryption keys.

## 7. Audit, retention and compliance

| Item | Status |
|---|---|
| Every commit, approval and cancellation recorded with actor and correlation id | **Exists** (`audit_log`, `operations`, immutable receipts) |
| Audit export for a date range | **Small add** (section 4) |
| Tamper evidence (hash chain) | **Roadmap** |
| Retention schedule for transcripts and audit | **Not built.** See `data-and-analytics.md` CR draft B. Needs owner decision on durations. |
| Right to delete a person's data | **Not built.** Soft route: disable the user (exists), null the raw turn text of their jobs (draft B). |
| Access logging of reads | **Not built.** Cloud Run request logs exist; app-level read audit does not. |
| Security review artefacts (data flow, threat model, DPA text) | **Roadmap**, but write a two page data flow from `architecture.md` section 2 and 11; it answers most questionnaires. |
| Penetration test, SOC 2 | **Roadmap**; do not claim. |

## 8. Analytics hand-off

The `analytics` schema in `data-and-analytics.md` is the read side of integration: a customer's BI tool gets seven views and a read-only role, with pseudonymous technician keys. That is the cheapest "easy enterprise integration" demo after the ERP: connect any SQL client and see parts demand and repeat repairs. Compile-tested, row logic untested.

## 9. Summary table

| Capability | Status | Effort | Owner | Touches a frozen file |
|---|---|---|---|---|
| ERPNext adapter | exists, live acceptance not run | owner and Worker time | Worker | no |
| Fake ERP for tests and demos | exists | none | Worker | no |
| Generic webhook ERP adapter | small add | 2 to 3 days | Worker | no, if it maps onto the 11 methods |
| SAP, Oracle, Dynamics adapters | roadmap | 1 to 2 weeks each, estimate | Worker | no |
| Google Sign-In, invites, roles | exists | none | Core | no |
| Domain allow list | small add | hours | Core | no |
| OIDC (Entra, Okta) | small add | 1 to 2 days | Core | migration for the provider check |
| SAML, SCIM | roadmap (use a broker) | weeks | Core | yes |
| Outbound webhooks | small add | 2 days | Worker | new migration, change request |
| Audit export | small add | half a day | Core | `docs/api.md` change request |
| Integration service identity | small add | 2 days | Core | `docs/api.md`, `vocab.py` |
| Analytics schema and role | small add | half a day | Core | new migration, change request |
| Multi-tenant shared database | roadmap | weeks | Core | yes |
| Retention and delete | small add after owner decision | 1 day | Core, Worker | new migration |
