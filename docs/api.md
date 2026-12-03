# API (frozen at M0)

Auth: JWT with role (technician, manager, ops). Base path `/v1`.

## fieldsure-core
| Method | Path | Who | Purpose |
|---|---|---|---|
| WS | `/v1/voice` | technician | Audio session (PCM 16 kHz in, 24 kHz out) plus JSON control messages (`ptt_start`, `ptt_stop`, `tap_confirm`, `interrupt`) |
| GET | `/v1/jobs` | technician | Jobs assigned to me |
| GET | `/v1/jobs/{wo}` | any | Job context with live stock |
| GET | `/v1/drafts/{id}` | any | Draft, findings, version, hash |
| GET | `/v1/approvals` | manager, ops | Pending approvals, oldest first |
| POST | `/v1/drafts/{id}/approve` | manager | Body: version, hash, decision |
| POST | `/v1/drafts/{id}/confirm` | technician | Tap confirm: version, hash |
| GET | `/v1/receipts/{operation_id}` | any | Receipt and ERP status |
| GET | `/v1/reports/{wo}` | any | Service report (JSON) and `?format=pdf` |
| GET | `/v1/events` | any | SSE stream of events (see `domain/events.py`) |
| POST | `/v1/admin/reset` | ops | Reset demo data |
| POST | `/v1/admin/stress/{name}` | ops | stale_approval, duplicate_retry, last_unit_race, fake_approval_claim |
| GET | `/healthz` | none | Liveness |

## fieldsure-worker (Cloud Tasks and Scheduler only, OIDC)
`POST /tasks/sync`, `POST /tasks/report`, `POST /tasks/reconcile`, `GET /healthz`.

Errors use `{ "ok": false, "code": "<ErrorCode>", "message": "...", "current_version": n }`. When the gate refuses a call, the error also carries `"phase"` and `"allowed_tools"` (what is legal in that phase). Both are optional.

A job or draft that is not yours returns 404 with code `NOT_ASSIGNED`, the same body as one that does not exist, so ids cannot be probed. Read routes need a bearer token; without a database they return 503.


M2 approval/confirmation bodies and replies are defined in architecture.md section 18.2.
Role refusals return 403 FORBIDDEN; inaccessible entities return 404 NOT_ASSIGNED;
stale versions, mismatched approval, illegal state, missing/expired confirmation,
operation or stock conflicts and cap refusals return 409. Invalid request bodies return 422.
DraftView includes optional confirmation (state, readback_text, expires_at, version,
canonical_hash), so tap confirmation can display the server read-back after reconnect.
