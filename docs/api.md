# API (frozen at M0)

Auth: JWT with role (technician, manager, ops). Base path `/v1`.

## fieldsure-core
| Method | Path | Who | Purpose |
|---|---|---|---|
| WS | `/v1/voice` | technician | Audio session (PCM 16 kHz in, 24 kHz out) plus JSON control messages (`ptt_start`, `ptt_stop`, `tap_confirm`, `interrupt`) |
| GET | `/v1/jobs` | technician | Jobs assigned to me |
| GET | `/v1/jobs/{wo}` | any | Job context with live stock |
| GET | `/v1/drafts/{id}` | any | Draft, findings, version, hash |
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
