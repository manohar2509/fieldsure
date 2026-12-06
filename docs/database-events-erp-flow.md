# Database, notifications and ERP: current flow

Read-only review on 6 December 2026. No application configuration, business data or ERP records were changed. Staging Worker is `fieldsure-worker-staging-00034-8ct`, with ERP_MODE=fake and OUTBOX_POLLER_ENABLED=false; the outbox scheduler is PAUSED. These are current runtime observations, not just deployment defaults.

## Database flow

Browser REST and voice tools call Core. Core reads/writes Postgres using a process-shared pool; server workflows validate ownership, safety epoch, draft version, approvals and confirmation. The browser and Gemini never connect directly to Postgres. ADK conversation state is a separate projection/archive; staging uses managed Agent Engine storage.

An accepted business change updates durable job/draft/approval/receipt/inventory records. Relevant audit entries are saved in audit_log in the same transaction. A committed transaction needing ERP delivery also inserts a durable PENDING outbox record, with the operation snapshot and event ID. A NOTIFY message is a separate transient change hint, not the durable audit/outbox row and not a complete event-sourced archive.

```mermaid
flowchart TD
    A[Browser request or voice tool] --> B[Core validates current business rules]
    B --> C[One Postgres transaction]
    C --> D[Save business records and relevant audit entries]
    C --> E[Save ERP outbox row when required]
    C --> F[Queue Postgres NOTIFY]
    F --> G[COMMIT releases notification]
    G --> H[One shared listener per Core process]
    H --> I[Authorized SSE updates to screens]
    H --> J[Job-scoped signals to voice reducer]
    I --> K[Read current authorized state from API]
    E --> L[Delivery dispatcher when enabled]
    L --> M[Worker ERP adapter]
    M --> N[ERPNext REST writes with event IDs]
    N --> O[Worker records SYNCED and ERP references]
    O --> G
```

A rollback cancels the database changes and their transaction's NOTIFY. Notifications go to currently listening connections and have no disconnected-client replay. Core fans one listener out to bounded in-memory subscriber queues. Screens use authorized SSE; voice subscribes to the same hub. Overflow/reconnect causes resync; voice already handles resync by reopening from Postgres. Visible screens also reconcile every 45–60 seconds. Database reads still authorize each event for the browser recipient. No connection is permanently assigned per browser: query pools are shared; Core has one dedicated heartbeat-managed listener per process.

## Resource ownership and actual ERP integration

| Resource | Current source/update path |
| --- | --- |
| Parts, fitted-equipment catalogue, aliases, client contracts, prices, initial inventory | Synthetic Postgres seed. No automatic comprehensive ERP master-data importer was found in the current application path. |
| Jobs and assignments | Seed plus Ops dispatch/assignment and technician claim workflows. |
| Accounts and reporting-manager mapping | Ops provisioning and profile administration. |
| Drafts and requested quantities | Technician voice/tools, accepted through Core workflows. |
| Approval decisions | Authorized manager through Core, bound to draft version/hash. |
| Local reserved/on-hand quantities | Core commit, cancellation and completion transactions. |
| Latest external stock mirror | Worker fetches adapter stock and publishes stock_mirror atomically; ERP_MODE selects real versus fake source. |
| ERP stock and documents | ERP users/stock processes; FieldSure Worker also creates applicable reservation, quotation, visit, stock issue, invoice/credit or compensation documents through the adapter when enabled. |

The job stock read is Core -> protected Worker stock-refresh HTTP -> adapter.get_stock -> stock_mirror -> new authorized Core snapshot. Database connections are released during HTTP/ERP waits. Real ErpNextAdapter reads `/api/resource/Bin` for item/warehouse actual_qty and reserved_qty, using configured warehouse mapping. It does not import all Item, Asset, Customer, Contract or pricing master data. Availability is conservatively bounded by both local inventory availability and a fresh ERP mirror, using the smaller amount rather than adding the two sources.

Today staging takes that path through FakeErpAdapter, which starts from the synthetic inventory fixture. Therefore successful staging stock-refresh HTTP is not proof of a live ERP stock fetch.

Historical live adapter and real-worker/outbox checks against ERPNext v16 are documented in [runbook: Live ERP acceptance gate](runbook.md#live-erp-acceptance-gate-4-dec-2026), including cleanup and outage-simulation limits. This does not establish that staging is currently using that ERP.

A standalone read-only request during this review successfully fetched two Bin rows from `erpnext-fieldsure.m.frappe.cloud` using the real adapter and existing configured credentials:

| Part | Warehouse | Actual | Reserved | Available in queried Bin |
| --- | --- | --- | --- | --- |
| PT-01 | DEPOT-MADHAPUR | 1 piece | 1 piece | 0 |
| RF-410A | V-17 | 5,000 g | 5,000 g | 0 |

No EV-01 Bin row was returned for the query. No reservation cause is inferred from these balances. This request did not write the staging mirror, enable the real adapter, enable delivery or create/change ERP records. Switching to real ERP requires resolving the actual stock/part/warehouse mapping and reservation situation, plus an approved end-to-end acceptance run.

## Durable ERP delivery and messaging recommendation

Outbox survives process failure. When enabled, a dispatcher scans eligible rows and either delivers directly or enqueues an event ID to Cloud Tasks. A configured scheduler can also invoke reconcile. Those implementations exist, but current staging delivery is off. Worker owns ordering by work order and checks predecessor state; Cloud Tasks alone does not provide that business ordering. ERP writes use fieldsure_event_id and lookup-before-create for retry recovery. Failed delivery does not roll back an already-authorized local transaction; it remains pending or failed for recovery.

Recommendation: retain Postgres business authority, LISTEN/NOTIFY for screen/voice wakeups and durable outbox for ERP commands at the current scale. Use the existing Cloud Tasks path for controlled ERP retries/rate limiting when enabling delivery. Moving notifications to a broker would remove listener connections only, not transactional reads, permission checks or ERP/outbox database usage.

Pub/Sub becomes useful for multiple independent consumers, retained messages and larger cross-service event distribution. If introduced, publish through a durable transactional event outbox/relay rather than separately writing Postgres and publishing a message with an unprotected failure gap. Consumers must tolerate retries and recheck current business facts. The existing ERP outbox is not automatically a complete general-purpose domain-event log.

A single shared Pub/Sub subscription delivered to a load-balanced Core URL is not equivalent to Postgres broadcast: one instance can receive a message while another holds the browser needing it. Any replacement requires explicit instance/subscriber routing or a shared realtime fanout tier. Adding a broker solely to save one listener per Core process is not justified by the current measured two-instance deployment.

Official references checked: [Postgres 16 NOTIFY](https://www.postgresql.org/docs/16/sql-notify.html) and [Cloud Tasks versus Pub/Sub](https://docs.cloud.google.com/tasks/docs/comp-pub-sub).
