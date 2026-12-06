# Live session continuity acceptance, 6 December 2026

## Target and authorization

Local source `f80d153`, real pinned ADK Runner and Vertex Gemini `gemini-3.8-live`, project `vaani-field-copilot-2026`, region `asia-south1`. Dedicated disposable business and ADK Postgres databases; synthetic technician T-17 and job WO-4412. No Cloud Build/revision applies: this was not a deployment or staging run. No real browser, physical microphone, managed Agent Engine session backend or ERP acceptance is claimed.

Owner approved up to six additional provider attempts, total cap 54, and 120 seconds of synthesized input audio for this run. Existing shared ledger: `~/Library/Application Support/Claude/side-session-notes/local_c1d4f799-dca0-4891-b535-9edb1be00ee3/rehearsal/budget.json`. It was locked and updated in place, never reset, copied or initialized. The platform model hook reserves before each actual ADK provider connection attempt, including fallback. Budget checks fail closed for missing/invalid ledgers.

Run: 5 December UTC / 6 December IST. Exact start/end timestamps, safe synthetic IDs, transcripts, token usage and attempt sequence are in [structured evidence](session-resumption-live-2026-12-06.json). Before: 48 attempts, 84.6274375 audio seconds. After: 54 attempts, 91.4711875 audio seconds. Additional input charged: 6.84375 seconds, including trailing silence. Model output audio was also generated; its byte counts and usage are recorded separately, not confused with the input allowance. No further live attempt is authorized by this exhausted cap.

## Observed outcomes

| Case | Attempts | Observation | Verdict |
| --- | --- | --- | --- |
| Fresh session | 49 | Provider ready, issued handle, spoke saved 500 g draft. Synthetic question transcribed; get_job_context returned DRAFTING. | PASS lifecycle; speech-answer completion PARTIAL |
| Clean reconnect | 50 | Same ADK ID, supplied handle, no fallback. Completed spoken answer retained R410A, 500 grams, V-17. | PASS |
| Mode change to PTT | 51 | Same ADK ID, no handle supplied. Fresh provider spoke current draft facts. | PASS context/config selection; no PTT microphone gesture claim |
| Invalid-handle fault | 52, 53 | Rejected injected invalid handle, exactly one attempt without handle; same ADK ID and draft facts recovered. | PASS |
| Unclean takeover | 54 | New linked ADK generation 2, no old handle; draft context survived. Old writer emitted a fenced PermissionError instead of appending to replacement history. | PASS |

No transaction for the probe job was committed. All opened adapters were closed and both disposable databases dropped. There was no staging reseed, reservation, deployment or ERP write.

## Evidence limits and harness correction

The first audio-question test stopped after a tool-related turn_complete, while its spoken answer was still starting. That is partial speech-answer evidence, not a product response-completion pass. The reconnect question did finish and spoke the correct quantity/source. The harness has since been tightened to require a finished output transcript before accepting turn completion. Its first checkpoint now also uses the shared profile-language instruction. These harness refinements were not rerun live because the cap is exhausted.

The run establishes real-provider adapter lifecycle behavior. It does not establish physical capture/playback behavior, every business flow, deployment health or the managed Agent Engine storage contract. Prior real-browser acceptance used a fake provider; it must not be combined with this direct-adapter run to imply a single real-browser/Gemini end-to-end run.

## Separate managed storage check

After the Gemini run, [managed storage evidence](session-storage-managed-2026-12-06.json) verified the existing `fieldsure-sessions` Agent Engine instance with one disposable synthetic record. Caller-selected ID, state delta and history survived a new service instance. No degraded writes occurred; the record was deleted and absence verified. No Gemini connection or new cloud infrastructure was created. Combined managed-storage/Gemini/browser acceptance remains outside this result.

## Regression checks

The counter now intentionally refuses missing ledgers. Three older test fixtures assumed automatic initialization; they were updated to supply explicit disposable ledgers, preserving their cap assertions. New negative and concurrent reservation checks cover rejection before provider entry and atomic cap enforcement. Final Python suite: 1,548 passed; real-Postgres suite: 384 passed; Ruff and mypy passed. The previous 744-test web/build pass still covers the unchanged web source.
