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

Initial fix `e6496eb` deployed as Cloud Build `cf821e52-9b86-44db-98af-ec4a024d3be1`
(SUCCESS, 5m24s). Revisions at 100% traffic: Core `fieldsure-core-staging-00021-7lm`,
Worker `fieldsure-worker-staging-00020-k8q`, Web `fieldsure-web-staging-00015-zpr`.

Targeted attempts so far, using separate synthetic `WO-4543`:

- Session 39 stopped on a temporary harness timestamp-field error after a poorly transcribed
  synthetic English clip. No draft was created. This failed attempt counts toward the cap.
- Sessions 40 and 41 used synthetic Hindi speech, with Ravi's saved Telugu-English responses.
  Asking for the gas type created no gas line. The short bare-yes clip was not transcribed,
  so it does not establish the live quantity guard; that guard is covered by regression tests.
- An explicit 5 kg produced the exact client-limit refusal; Priya had no request. A reconnect
  repeated that refusal. An explicit correction to 2 kg and manager request produced
  `AWAITING_APPROVAL` and the current version in Priya's queue. The synthetic request was
  rejected during cleanup, never approved or committed; no stock reservation was created.
- The live run exposed an additional case: missing stock source plus R09 means the underlying
  request error is `INSUFFICIENT_STOCK`, hiding the client cap in the voice reply. Follow-up
  answers incorrectly suggested choosing stock was enough to send approval. The follow-up
  fix attaches the current client-cap sentence to that refusal too and triggers the same
  corrective reducer instruction. 141 focused tests and lint passed for this change.
- Ledger now reads `runs=41`, `audio_s=23.139812500000005`. The owner's original `WO-4412`
  remains version 4 with its original hash and phase; it has not been edited.

## Final deployment and verdict

**PASS for the targeted approval-refusal and correction path; broader voice acceptance remains
incomplete.** Follow-up `9d8959e` deployed in Cloud Build
`b7ca68b9-3a20-4854-87a7-2df9b0f5d55b` (SUCCESS). Ready revisions at 100% traffic: Core
`fieldsure-core-staging-00022-sws`, Worker `fieldsure-worker-staging-00021-rwm`, Web
`fieldsure-web-staging-00016-pkf`. Final offline verification: all 1,880 Python tests on real
Postgres passed, ruff and mypy passed. The preceding web checks passed all 677 tests, lint,
typecheck and build; no web code changed in this incident fix.

[The machine-readable trace](ravi-approval-live-2026-12-05.json) preserves all attempts,
transcripts, state snapshots and action timelines. Failed attempts are included:

- Session 42, `WO-4544`, push-to-talk: the gas-type request and a longer yes both asked for
  weight without adding gas. The explicit 5 kg and subsequent approval/status questions gave
  the client-cap refusal. A later short synthetic stock-source utterance was transcribed as a
  different sentence; the model removed the gas line. This is an unresolved speech/intent
  accuracy failure, not a successful source-choice test. No commit or reservation followed.
- Session 43, `WO-4545`, push-to-talk: no invented weight after gas type or yes. The first
  explicit 5 kg request led to a part-resolution question rather than a patch. The strict
  script stopped, so this attempt does not pass the complete target path.
- Sessions 44 and 45, `WO-4546`, push-to-talk, synthesized Hindi input and saved Telugu-English
  output: all seven scripted utterances were transcribed and answered. Gas type and yes created
  no gas line. Explicit 5 kg produced a blocking R09 and no Priya request. The send question
  prompted a stock-source question (also required); the status question and the reconnect
  spoke "Client limit daatindi. Request pampaledu. Quantity marchala?" No false sent/waiting
  claim occurred. Explicit correction to 2 kg produced 640,000 paise and a current-version
  request in Priya's queue: draft `5255aa3b-0467-4971-96f7-5c14a1b7849f`, version 3.
  Vira then correctly said "Manager ki pampincha. Decision vache varaku wait cheyyandi."

Cleanup: voice sockets closed and temporary role sessions logged out. `WO-4543` and `WO-4546`
test requests were rejected through the normal manager route. All test jobs have no outstanding
reservation and no test request left in Priya's queue. Their drafts/actions remain as synthetic
evidence; no seed, deletion, business commit, ERP delivery or promotion was performed.

Final shared ledger: **45/50 sockets, 59.3175 new recorded input audio seconds**. This session
opened seven sockets, including the failed harness attempt; no ledger reset or replacement.
The original `WO-4412` still has version 4 and the original hash above, in `DRAFTING` with no
approval. Its quantity was not silently reduced. Staging remains fake ERP, delivery off.

These targeted checks are not three clean full rehearsals. Continuous-mode recognition of
short clips, the observed unintended draft removal, physical microphones and actual ERPNext
sync remain outside a clean acceptance claim. A human must review the read-back before any save.
