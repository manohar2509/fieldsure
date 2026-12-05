# Equipment part selection investigation, 5 Dec 2026

Status: fixes under verification. Live checks have not started.

## Incident and causes

Ravi's saved conversation on WO-4420 (VRF-05) repeatedly offered parts and rejected their selection. The voice context exposed warehouse stock and contract coverage across equipment without an authoritative fitted catalogue. Neither stock nor coverage proves fitment. Fan motor, compressor contactor and filter drier were incorrectly offered for this asset.

The generic name Pressure transducer matched the unfitted PT-01 before considering fitted suction/discharge variants. Combined catalogue ID and description (RF-410A refrigerant gas) could also fail resolution. Resumed draft summaries omitted part IDs and warehouse IDs, allowing invented identifiers in subsequent edits.

## Fix and offline evidence

Voice initial, refreshed and unresolved-part contexts now carry an explicit fitted catalogue and filter stock/coverage to it. The prompt restricts suggestions to that catalogue. Generic names require a fitted variant choice; explicit incompatible IDs remain rejected. Exact catalogue ID plus description resolves. Draft summaries retain identifiers for quantity edits after reconnecting.

Real Postgres tests cover every seeded asset's offered names, incompatible IDs, variant selection, draft mutation and resume. No REST contract, schema, stock rule or confirmation guard changed.

## Live authorization and method

Owner explicitly approved “Use the remaining 5 sessions” for this part-selection check. The shared external ledger starts at 45 sockets and 59.3175 audio seconds, total cap 50 (verified 17:36 UTC). Ledger: `/Users/manohar/Library/Application Support/Claude/side-session-notes/local_c1d4f799-dca0-4891-b535-9edb1be00ee3/rehearsal/budget.json`. Each attempted socket is charged before opening; audio is counted before sending. This approval applies only to this run. No staging reseed, original-job edit, ERP delivery or repair commit is planned. Separate synthetic work orders will be used.

## Results

Full Python suite: 1,894 passed on real Postgres. Ruff and mypy passed (142 source files). Deployment and live verification pending.
