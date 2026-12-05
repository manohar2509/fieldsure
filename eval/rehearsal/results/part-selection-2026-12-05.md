# Equipment part selection investigation, 5 Dec 2026

The reported list-and-reject loop is fixed on main and staging. Telugu live list, variant clarification and selection passed. Reconnect editing passed. One Hindi synthesized utterance was mis-transcribed as a specific variant; speech recognition is not fully accepted.

## Incident and causes

Ravi's saved conversation on WO-4420 (VRF-05), 16:53:48 to 16:55:14 UTC, repeatedly offered parts and rejected their selection. [Saved turns and action log](part-selection-2026-12-05-original.json) reproduce the incident; no draft was created. The voice context exposed warehouse stock and contract coverage across equipment without an authoritative fitted catalogue. Neither stock nor coverage proves fitment. Fan motor, compressor contactor and filter drier were incorrectly offered for this asset.

The generic name Pressure transducer matched the unfitted PT-01 before considering fitted suction/discharge variants. Combined catalogue ID and description (RF-410A refrigerant gas) could also fail resolution. Resumed draft summaries omitted part IDs and warehouse IDs, allowing invented identifiers in subsequent edits.

## Fix and offline evidence

Voice initial, refreshed and unresolved-part contexts now carry an explicit fitted catalogue and filter stock/coverage to it. The prompt restricts suggestions to that catalogue. Generic names require a fitted variant choice; explicit incompatible IDs remain rejected. Exact catalogue ID plus description resolves. Draft summaries retain identifiers for quantity edits after reconnecting.

Real Postgres tests cover every seeded asset's offered names, incompatible IDs, variant selection, draft mutation and resume. No REST contract, schema, stock rule or confirmation guard changed.

## Live authorization and method

Owner explicitly approved “Use the remaining 5 sessions” for this part-selection check. The shared external ledger starts at 45 sockets and 59.3175 audio seconds, total cap 50 (verified 17:36 UTC). Ledger: `/Users/manohar/Library/Application Support/Claude/side-session-notes/local_c1d4f799-dca0-4891-b535-9edb1be00ee3/rehearsal/budget.json`. Each attempted socket is charged before opening; audio is counted before sending. This approval applies only to this run. No staging reseed, original-job edit, ERP delivery or repair commit is planned. Separate synthetic work orders will be used.

## Results

Full Python suite: **1,894 passed**, including real Postgres tests. Ruff and mypy passed (142 source files). Web lint, type checking, 677 tests and production build passed on main. No web code changed.

- Main fix: `c97b25b`. Cloud Build `3e431e65-ae69-4229-bd68-d5bacb251ebf`: SUCCESS.
- Core `fieldsure-core-staging-00023-vrl`, Worker `fieldsure-worker-staging-00022-rw9`, Web `fieldsure-web-staging-00017-2fs`: all Ready, 100% traffic.
- Client: Python VoiceClient on macOS with synthesized 16 kHz PCM, actual staging websocket and real Gemini, push-to-talk. Ravi T-17 saved profile stayed `te-en`. Ops O-01 created synthetic VRF-05 jobs; Priya M-03 handled cleanup. No physical microphone/browser acceptance is claimed.
- Live execution: 17:45:18 to 17:49:12 UTC, 23:15:18 to 23:19:12 IST, 5 Dec 2026. Follow-up manager cleanup for the first job is recorded in its evidence.

| Check | Result |
|---|---|
| WO-4547: incompatible expansion valve | Rejected; no draft created. |
| WO-4547: ask fitted parts | Only discharge transducer, suction transducer and R410A listed. |
| WO-4547: explicit suction selection | PT-S one piece accepted via procurement. |
| WO-4547: reconnect, edit suction to two | Same PT-S line changed to two, version 5; no UNKNOWN_LINE. |
| WO-4548: Telugu fan motor request | Rejected; no draft created. |
| WO-4548: Telugu fitted-parts list | Only the same three fitted parts offered. |
| WO-4548: Telugu generic pressure sensor | Asked discharge or suction; no draft before selection. |
| WO-4548: select offered suction | Exactly PT-S one piece accepted, version 2. |
| Repeat-repair approval | Both test jobs appeared in Priya's queue; rejected through normal manager API during cleanup. Zero test requests remain pending. |

WO-4547 draft `dee47d5b-02e8-41cb-b3c9-2599456d3103` reached version 5, hash `fb6a32fedb255c0f9b2237fc4c05a79084b4b2a7519dde74a68392325e043317`. WO-4548 draft `3caa1f82-42e7-4c0f-90aa-41614bff5424` reached version 2, hash `a5b95ec7e16a46148c17cedbde27e36e3d65d00666681813473c3c120194e628`. Full version/hash snapshots, transcripts, timestamps and durable tool actions are in the [Hindi/reconnect evidence](part-selection-2026-12-05-live.json) and [Telugu evidence](part-selection-2026-12-05-telugu.json). Exact model tool arguments/session epochs were not captured by this harness; durable actions and real-Postgres tests establish the accepted revisions. This was targeted part-selection verification, not the full A1 to A22 acceptance matrix.

## Remaining limit and cleanup

The Hindi synthetic input “प्रेशर ट्रांसड्यूसर एक पीस चाहिए।” was transcribed as “Pressure transducer (discharge) ek piece chahiye.” Gemini then selected PT-D. The input did not specify discharge, so this is a speech-recognition error, not a clean generic-variant pass. Both PT-D and the later explicitly requested PT-S were left in that synthetic draft, and its approval was rejected; neither was committed. The Telugu run correctly preserved ambiguity and asked which variant. The current server uses the transcript, so these fixes do not detect that recognition error. This run does not establish general speech accuracy. Technician read-back/confirmation remains required before any commit.

The original WO-4420 job context was unchanged in both checks. No staging reset, repair commit, reservation or ERP delivery occurred. Temporary role sessions were logged out. ERP remained fake and the outbox poller off. Manager cleanup used the normal version/hash-bound decision endpoint.

Shared ledger reconciled **45 → 48 sockets**, **59.3175 → 84.6274375 audio seconds**. Three attempted connections (including reconnect), 25.3099375 seconds sent. Two sockets were unused; approval for this run does not authorize future runs.
