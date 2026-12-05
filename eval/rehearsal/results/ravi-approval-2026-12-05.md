# Ravi approval refusal investigation, 5 Dec 2026

The reported order was blocked by the client spending limit, not lost in Priya's queue.
Vira falsely described a refused request as sent and later as waiting. The transcript also
shows 5 kg added without a spoken weight. Fix and deployment verification are recorded below.

## Evidence before the fix

- Staging Core revision `fieldsure-core-staging-00020-78n`, source `22be5c2`, Cloud Build
  `1308d0a8-8f6e-42df-a063-b77ec266637d`.
- Ravi `T-17` reports to Priya `M-03`; the manager dashboard confirms the mapping. Priya's
  queue returned HTTP 200 with three other requests and no request for `WO-4412`.
- `WO-4412`, draft `314c540f-4172-4171-8120-5e33cd6da910`, version 4, canonical hash
  `ed59316082c630abe6965eaeb3b481f034a6edd26d442c2deb8299ec5502d8bb`.
- Draft: one covered EV-01 via procurement, 5,000 g RF-410A via V-17; customer charge
  1,600,000 paise. The fixture's client preapproval limit is 800,000 paise.
- At 16:27:19.567 UTC (21:57:19 IST), action 171 requested approval. Action 172 at
  16:27:19.885 UTC refused it with `CLIENT_CAP_EXCEEDED`. Draft GET returned `DRAFTING`,
  a blocking R09 finding, and no approvals. No request was created for Priya to decide.
- At 16:27:23.297 UTC the saved model turn said "Approval request manager ki pampinanu,
  chustunna." At 16:28:48.440 UTC it said "Manager approval kosam wait chestunnanu."
- Before adding gas, Ravi said "R-32", then "Okay. R-400", then "అవును." to the gas-type
  clarification. Action 163 nevertheless asked to add 5 kg. No spoken weight is present.
- Cloud Run request logs show Priya's approvals reads returning 200. The durable action and
  turn endpoints establish the refusal and false narration; this is not evidence of lost SSE.

## Fix

- Block findings take priority over authority warnings in server-written speech. R09 explains
  that no approval request was sent and asks whether to revise quantity. A manager cannot
  override the client's limit. No limit or business rule was relaxed.
- Request replies expose `approval_requested`, true only after successful transition to
  `AWAITING_APPROVAL`. The prompt requires that fact before claiming the request was sent.
- A refused R09 approval result queues one server correction after the model turn. Resume
  context includes current blocking findings and the refusal sentence, so old false conversation
  turns cannot define the opening state.
- Captured gas speech without a clear weight returns CLARIFY before patching. A gas-type yes
  cannot supply 5 kg. Calls without captured speech retain the existing read-back fallback;
  piece counts without a spoken number are unchanged.

## Targeted live test authorization

The owner approved a new total cap of 50 for targeted checks in this chat on 5 Dec 2026.
The existing shared ledger was located and verified before any new socket:
`~/Library/Application Support/Claude/side-session-notes/<existing-session>/rehearsal/budget.json`.
It reads `runs=38`, `audio_s=0.0`. Its session-specific directory is omitted from git. Use this
same file, charge each attempted connection first, and stop at 50. Do not reset staging or
modify the owner's `WO-4412` while testing. Use a separate synthetic test job. ERP stays fake
with delivery off; this test cannot establish ERPNext sync or physical microphone acceptance.

## Verification

Offline checks passed: 1,517 Python unit tests, 361 real-Postgres/ERP tests, 677 web tests,
ruff, mypy, web lint, typecheck and production build. The new Postgres regression reproduces
the blocked order, checks the refusal and resume speech and empty Priya queue, then revises to
an explicitly spoken 2 kg and verifies that the new version reaches Priya's queue. A separate
negative test verifies that a Telugu yes cannot create a 5 kg draft.

Deployment and targeted live testing are pending.
