# FieldSure

A voice agent for commercial HVAC repair jobs, built on Gemini Live. A technician speaks a repair request in Hinglish or Telugu-English. FieldSure checks the contract, repeat-repair history, stock and spending caps, gets manager approval when needed, reads the order back, waits for "haan confirm", and then commits one transaction that syncs to a live ERPNext.

Team Vaani. Build with Google Gemini, Track 2 (Voice-Driven Agentic Workflow).

Status: M0 foundations (frozen interfaces and skeleton). See `docs/design.md` for the plan and `docs/spec-v4.2.md` for the safety model.

## Run locally
```
cp .env.example .env
make dev
make test
```

## Layout
`services/core` voice gateway, workflow, rules, approvals, commit. `services/worker` ERP sync, reports, reconciler. `apps/web` technician, manager and ops screens. `erp/` ERPNext seed and checks. `eval/` noise tests and scorecard. `infra/` Cloud Build and deploy scripts.
