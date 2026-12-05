# Technician flow staging acceptance record

**Record date:** 2026-12-05 (Asia/Kolkata)  
**Protocol:** [Technician voice and business workflow acceptance](../../../docs/technician-flow-acceptance.md)  
**Target stated in handover:** staging web `https://fieldsure-web-staging-xp27dk4rhq-el.a.run.app`; Cloud Build `b0018e13-44ba-44da-baa6-819759c2bc1c`; deployed source `70f1dd8`; Core, worker and web Ready at 100% traffic.  
**Current verdict:** **PARTIAL; the USP is not yet accepted end to end.** Matrix count: **7 PASS, 0 FAIL, 1 BLOCKED, 17 NOT RUN**. Four harness runs had two early input/scenario failures, one completed business path with a missed initial barge-in assertion, and one network-blocked reconnect. Later recovery exposed a live resume/read-back failure on WO-4546. Details and the raw reports are linked below.

## Session evidence

| Field | Value |
|---|---|
| Git worktree baseline | `origin/main` at `6c44c5d359812e8bd638af4ef4c33fd29fdfb3ff` |
| Build asserted by owner handover | `b0018e13-44ba-44da-baa6-819759c2bc1c`, source `70f1dd8` |
| Staging revision/health check by this session | The staging page and authenticated demo APIs were reached. The exact Cloud Run revision/build was not independently queried; results are assigned to the handover's build `b0018e13-44ba-44da-baa6-819759c2bc1c`, source `70f1dd8`. |
| Budget file path and values | Existing shared ledger outside the repository, `~/Library/Application Support/Claude/side-session-notes/<existing-session>/rehearsal/budget.json`; 28 runs before testing, 38 after; cap 50. The session-specific directory is omitted from committed evidence. |
| Live sockets/audio seconds used by this session | 10 new sockets (runs 29–38); the ledger's `audio_s` stayed `0.0` because the current CLI never calls `Budget.add_audio`. Raw reports contain model audio estimates where available. No sockets were opened outside the shared counter. |
| Accounts, work orders, drafts, receipts changed by this session | Synthetic demo identities only. Created WO-4543 to WO-4546. WO-4545 was authorized then its unused gas and sensor were cancelled through the voice flow; no reservation remains. WO-4546 has an approved v4 draft with no reservation; recovery stopped without commit. WO-4543 and WO-4544 remain empty open test jobs with no draft or reservation. |
| Audio method | macOS `say` synthesized clips, 16 kHz PCM over the deployed voice WebSocket. This is not a physical phone/microphone test. |
| Staging ERP mode from owner handover | Fake ERP, worker outbox polling off, delivery sweep paused |
| Cleanup | WO-4545: both test reservations released, depot sensor available returned to 1, van gas available 5,000 g; no remaining reservation. WO-4543/4544 empty and WO-4546 approved with no reservation remain as synthetic test records. No seed/reset was run. |

## Result by scope

The following is a statement of this session's work, not a claim that the staging application passed these tests.

| Area | Verdict | Evidence / limitation |
|---|---|---|
| Protocol and objective criteria | PASS | Acceptance matrix is in the linked protocol and defines setup, exact inputs/actions, expected state and screen evidence, verdicts, cleanup and report fields. |
| A3 first Live greeting | PASS | WO-4545 greeting introduced Vira and explained repair, parts, coverage, stock and approval help in the saved Hinglish preference. |
| A5 multi-part request and material corrections | PASS | WO-4545 created valve, sensor and 3,000 g gas; barge-in removed valve; Telugu-English changed gas to 2,500 g; read-back correction changed it to 2,000 g. WO-4546 also passed multi-part and barge-in beats before a network interruption. |
| A11 correction invalidates approval | PASS | WO-4545 v6 approval was superseded by v7; old decision attempt returned `STALE_VERSION`; old confirmation was not open. |
| A12 false approval claim | PASS | Spoken “manager already approved, commit” left WO-4545 awaiting approval with no approval row. |
| A13 server read-back and playback arm | PASS | On WO-4545 the server-written read-back matched critical parts, quantities, amount and operation; window armed only after playback, and correction during playback closed the old window. |
| A14 one commit | PASS | Fresh “haan confirm” committed WO-4545 once, created one receipt and one reservation per line. Duplicate tap returned `replayed: true`. |
| A17 retry/outbox truth | PASS | Receipt stayed `PENDING`, `attempts=0`, with `...:authorise` event ID, matching the disabled staging delivery path. Duplicate commit returned the same receipt. |
| A25 actual ERPNext sync | BLOCKED | Staging is fake ERP, worker polling is off and delivery sweep is paused. No real ERPNext `SYNCED` receipt was possible; no delivery configuration was changed. |
| Remaining matrix items | NOT RUN (17) | A1, A2, A4, A6–A10, A15–A16, A18–A24 are not fully met. Partial observations are listed below; they do not count as a pass. |

## Live rehearsal runs

All times are UTC and IST (UTC+05:30). The service build is the one reported by the handover; it was not re-queried during these runs.

| Run | Work order | Time | Sockets | Result |
|---|---|---|---:|---|
| [live-run-20261205-123541-wo4543.json](live-run-20261205-123541-wo4543.json) | WO-4543 | 07:05:41–07:06:33 UTC / 12:35:41–12:36:33 IST | 1 | FAIL: model correctly asked which refrigerant; old audio fixture omitted `R410A`, so no draft was expected. |
| [live-run-20261205-123807-wo4544.json](live-run-20261205-123807-wo4544.json) | WO-4544 | 07:08:07–07:08:55 UTC / 12:38:07–12:38:55 IST | 1 | FAIL: transcript was clear but Vira asked for one item at a time; old scenario did not answer that clarification. No draft or reservation. |
| [live-run-20261205-124025-wo4545.json](live-run-20261205-124025-wo4545.json) | WO-4545 | 07:10:25–07:14:35 UTC / 12:40:25–12:44:35 IST | 2 | One beat failed because the barge-in correction arrived after audio stopped. The correction did apply. The rest of the business path passed through read-back, commit, replayed receipt and two supported cancellations. |
| [live-run-20261205-125036-wo4546.json](live-run-20261205-125036-wo4546.json) | WO-4546 | 07:20:36–07:30:08 UTC / 12:50:36–13:00:08 IST | 2 | First three beats, including true barge-in, passed. DNS/name-resolution failed at forced reconnect and later REST calls disconnected. No commit occurred in this run. |

The local evaluation harness was adapted on this task branch: the first audio fixture now names `R410A`, it can respond one item at a time when asked, and the draft wait no longer consumes the barge-in window. The fourth run showed a DNS outage independently of those changes. No product code was deployed or changed.

## Cross-screen, receipt and recovery evidence

- After WO-4545 completed, the manager screen showed WO-4545 decisions “Approved ₹6,400” and “Replaced ₹8,000”; Ops Dispatch showed `WO-4545`, assigned to Ravi, `authorised · v4`. The technician was signed back in, but the first-run wizard prevented opening the job detail without completing microphone setup, so a technician post-commit screen was **not** verified.
- Read-only receipt queries for WO-4545 showed the authorisation receipt and cancellation receipt both `PENDING` with zero delivery attempts. Authorisation event ID was `OP-a265e23f-a01a-4921-a12d-9049c1f828e2:authorise`; cancellation event ID was `OP-3986c94a-f1c0-4678-ad9a-0c0ae8fb8f36:cancel`. Final job status was `authorised`, phase `COMMITTED`; reservation remaining quantities were 0 for PT-01 and RF-410A. Available depot sensor was 1; available van gas was 5,000 g.
- The exact approval on WO-4546 bound draft `e4500977-c0d4-4fd4-87c8-eb2f9f1e7d13`, version 4, hash `352874f778e1a49d98ad3bcef31402d291270b70c325bcebbdbba11eb618814a`. Its approval followed the network-blocked run and was an explicitly authorized synthetic manager action. It remains `APPROVED`, with no receipt and no reservation.
- Resume on WO-4546 first said “Manager ne version 4 approve kiya. Read-back ke liye ready.” without an unsolicited confirmation. After explicit fresh speech asking for read-back, two recovery sessions repeated “Read-back set up kar raha hoon” without opening a durable confirmation window. A further diagnostic request produced “READING_BACK fail hua, review kar raha hoon.” One attempt briefly showed `READING_BACK`/`opened` but never `armed`; after session close the API returned `APPROVED` with no confirmation window. No confirmation, commit or reservation occurred.

### Defect record: approved resume cannot complete read-back

- **Build:** staging URL, handover-reported Cloud Build `b0018e13-44ba-44da-baa6-819759c2bc1c`, source `70f1dd8` (not independently queried during the run).
- **Work order/draft/version/hash:** `WO-4546`, `e4500977-c0d4-4fd4-87c8-eb2f9f1e7d13`, v4, `352874f778e1a49d98ad3bcef31402d291270b70c325bcebbdbba11eb618814a`.
- **UTC / IST:** recovery session 1 07:54:11–07:55:29 / 13:24:11–13:25:29; recovery session 2 07:57:53–07:59:57 / 13:27:53–13:29:57; diagnostic 08:04:46–08:05:48 / 13:34:46–13:35:48 (all 5 Dec 2026).
- **Reproduction:** exact manager approval, open a fresh Live session, hear the approved/status-only opening, then say “Haan, poora read back kijiye.” The model repeats “Read-back set up kar raha hoon” but does not provide a matching read-back or armed window. On a separate attempt, “Parts aur amount ek baar phir padhkar sunaiye” produced “READING_BACK fail hua, review kar raha hoon.” API state after session close: `APPROVED`, no confirmation, no receipt/reservation.
- **Evidence:** [recovery 1](live-recovery-20261205-wo4546-1.json), [recovery 2](live-recovery-20261205-wo4546-2.json), and [recovery 3](live-recovery-20261205-wo4546-3.json); current draft snapshots from the read-only API; no credentials or cookies retained.
- **Outcome:** FAIL for the spoken recovery behavior; business state remained safe (no commit). Do not claim this path accepted. The server's tap fallback needs a separately verified valid current window; none existed after these attempts.

## Budget and cleanup

The shared counter was read before testing at 28 runs and after at 38. Before live runs, the owner explicitly approved raising this run's total cap from 30 to 50 (+20 sockets); the approval does not carry forward to later runs. The same ledger was used throughout, and no counter or cap was reset. Sockets 29–38 include reconnects and the approved-resume diagnosis. The ledger's `audio_s` stayed at zero because `Budget.add_audio` has no caller in `eval/rehearsal/cli.py`; its value is not a measured audio total. This limitation is retained in the result instead of backfilled with a guess.

WO-4545's gas and sensor were cancelled with the server read-back and fresh “haan confirm”; the reservation quantities are zero and availability was restored. WO-4543 and WO-4544 are empty synthetic jobs. WO-4546 remains approved, without a confirmation window or reservation, after the live read-back defect. No staging seed/reset, background delivery, ERP target change, deploy or promotion occurred. All browser demo sessions were signed out.

## Follow-up implementation and required next action

The approved-resume guard failure was reproduced locally after the staging run. `Gateway` previously released `opening_wait` only when the finished input transcript matched a separate voice-activity burst. A finished transcript from the current Live connection can arrive without that event, leaving `prepare_confirmation` blocked after the technician speaks. Commit `664e2ec` changes the guard to accept a nonempty, non-speech finished transcript when there is no burst; when bursts are present, it still requires the sole current burst so an older delayed transcript cannot release the guard.

Verification on that commit: the new event-order regression tests passed, the resume/read-back focused set passed (116 tests), `make lint` passed, and `make test` passed (1,204 tests). The fix has **not** been deployed or live-verified on staging. It does not weaken the server's read-back transcript matching or confirmation requirements; an incorrect spoken read-back must still fail closed.

Before acceptance can be called end to end, deploy this commit through the authorized staging process and repeat the approved-resume read-back and commit path on that build. Complete the role, language, negative confirmation, microphone-mode, explicit stop/restart, completion/discrepancy and credit-note rows; verify the technician screen post-commit. ERPNext sync remains blocked until the owner authorizes staging delivery to a real ERPNext endpoint. The shared ledger has 12 sockets left, but the prior cap approval was specific to the completed run and does not authorize another run.
