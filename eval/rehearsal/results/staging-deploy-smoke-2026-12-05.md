# Staging deployment and HTTP smoke record

**Date:** 5 Dec 2026 (IST)  
**Source:** `main` at `3f716e1`  
**Cloud Build:** `cd987467-9d7a-4180-944f-4c72ea6f281d`, SUCCESS, 10m31s  
**Scope:** deployment and non-voice smoke checks only; this is not technician workflow acceptance.

## Deployment

Cloud Build ran lint, unit and Postgres integrity tests, built and pushed Core, Worker and Web
images, ran the migration job, deployed the three staging services and passed the Core and Web
auth-config probes. On 5 Dec at 15:01 UTC / 20:31 IST, each service was Ready and serving 100% of
traffic:

| Service | Revision | Staging URL |
|---|---|---|
| Web | `fieldsure-web-staging-00013-p9p` | `https://fieldsure-web-staging-xp27dk4rhq-el.a.run.app` |
| Core | `fieldsure-core-staging-00019-xqb` | `https://fieldsure-core-staging-xp27dk4rhq-el.a.run.app` |
| Worker | `fieldsure-worker-staging-00018-nwp` | private Cloud Run service |

Core's `STOCK_REFRESH_WORKER_URL` resolves to Worker, and Worker has the configured Core
service-account allowlist. Staging remains `ERP_MODE=fake` and `OUTBOX_POLLER_ENABLED=false`.

## Smoke checks

Checks were sent through the Web origin. The synthetic technician login was logged out at the end;
no access token or refresh cookie was retained.

| Check | Result |
|---|---|
| Web root | HTTP 200, HTML |
| `/v1/auth/config` through Web | HTTP 200; demo login and Google client configured |
| Demo login as synthetic technician `T-17` | HTTP 200 |
| `GET /v1/jobs` | HTTP 200, 9 assigned jobs |
| `GET /v1/jobs/{id}` | HTTP 200, phase `COMMITTED`, 17 stock rows |
| Core to Worker stock refresh | Passed as part of job-context request; fake ERP configured |
| `POST /v1/auth/logout` | HTTP 200 |

The job-context request refreshed the stock mirror and created then revoked a temporary synthetic
refresh session. No seed/reset, business transaction, ERP delivery, promotion or live voice session
was performed. The refresh used fake ERP data and does not establish ERPNext stock or sync behavior.

## Still open

No Gemini Live voice socket was opened, so cancellation recovery, manager-timeout speech,
cross-screen voice flow and the three clean rehearsals remain unverified on this build. The prior
rehearsal record shows 38 of 50 sockets used, but its cap approval was specific to that completed
run. The shared rehearsal ledger could not be located under `~/.fieldsure` (only the separate
ablation call ledger was present). Locate the right ledger and record a new run-specific cap approval
before live voice testing. Keep ERP sync marked blocked while staging delivery is disabled.
