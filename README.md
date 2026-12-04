# FieldSure

A voice agent for commercial HVAC repair jobs, built on Gemini Live. A technician speaks a repair request in Hinglish or Telugu-English. FieldSure checks the contract, repeat-repair history, stock and spending caps, gets manager approval when needed, reads the order back, waits for "haan confirm", and then commits one transaction that syncs to a live ERPNext.

Team Vaani. Build with Google Gemini, Track 2 (Voice-Driven Agentic Workflow).

Status: M2 safe authorisation merged into main at `dcd8912`; M3 cancellation, M4 completion, enterprise auth and UX Release 1 are merged into main (start with `docs/HANDOVER.md`). Live Gemini, ERPNext and staging acceptance remain to be rehearsed. See `docs/architecture.md` section 18 for the authorisation contract, [the M3 contract](docs/M3-CONTRACT.md) for cancellation, `docs/runbook.md` for verification and setup, and `docs/spec-v4.2.md` for the safety model.

Next: [M2 to M3 handoff](docs/M2-M3-HANDOFF.md), including the merge recommendation,
live acceptance gate and cancellation implementation plan.

## Run locally
```
cp .env.example .env
make dev
make test
```

## Layout
`services/core` voice gateway, workflow, rules, approvals, commit. `services/worker` ERP sync, reports, reconciler. `apps/web` technician, manager and ops screens. `erp/` ERPNext seed and checks. `eval/` noise tests and scorecard. `infra/` Cloud Build and deploy scripts.
