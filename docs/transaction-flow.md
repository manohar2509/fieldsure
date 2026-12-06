# Transaction flow audit (5 Dec 2026)

For the full technician journey, microphone lifecycle and cross-screen state contract, see
[technician-flow.md](technician-flow.md). This file retains the earlier transaction audit and its evidence.

Summary: the owner's three reports have these causes. **A**: a covered, non-repeat, under-cap request needs no manager by design (rules R05, R06, R08, R10 only), and the screens never said so; worse, the draft view's `findings` was always empty, so even the technician's "waiting for manager" screen never showed a reason. **B**: on resume the agent was told to "validate" or, for an approved draft, to "immediately call prepare_confirmation", and a read-back window left open by the dead session was still counted as live. **C**: only failed read-backs were limited; there was no limit on prompts per draft version. Measured: manager notification 0.1 ms, manager list 7.7 ms (local, 20 runs). Fixes are in main-ready commits with tests. Live Gemini runs used: 0.

## State diagram (phase, from `services/core/domain/state/phase.py`)

```
IDLE --patch--> DRAFTING --validate: no warn finding--------------------------> (prepare_confirmation)
                   |  \--validate: warn (R05/R06/R08/R10)--request_approval--> AWAITING_APPROVAL
                   |                                   manager rejects -> DRAFTING (same version dead)
                   |                                   manager approves -> APPROVED
                   |      any material patch in any phase -> DRAFTING, new version, approvals and windows void
APPROVED / DRAFTING --prepare_confirmation (server writes read-back)--> READING_BACK (window, 120 s)
READING_BACK --playback ends, text matches--> AWAITING_CONFIRMATION (armed, 30 s)
AWAITING_CONFIRMATION --one fresh "haan confirm" or tap--> COMMITTED (one transaction, outbox, receipt)
any window --barge-in, other speech, expiry, reconnect, resume--> window closed, back to DRAFTING or APPROVED
COMMITTED --propose_cancellation / completion / credit note--> a new draft of its own kind
```

## Rules added by this audit

- **Approval needed (A).** `DraftView.findings` now carries the rule results for open drafts. The technician screen shows "No approval needed: covered, no repeat repair, under your limit" or the exact reasons (repeat repair, over your limit, coverage not confirmed); Ops' draft card shows the same in English. Strings: `apps/web/src/core/copy.ts` (`noApproval`, `approvalBecause`, `reason*`), en, hi-en, te-en.
- **Resume (B).** A new Live session first closes read-back windows the old session opened (they can never arm for a new session). The first turn then says the phase in one server-written sentence and waits: no validate, no request, no read-back until the technician asks to go on or taps Confirm. A live approval decision still starts the read-back at once. A new socket now starts the reducer from the stored phase. The opening guard releases on a nonempty finished input transcript from that Live session; if voice-activity bursts are present, the transcript must match the sole current burst. This handles Live streams that omit or reorder voice-activity events without allowing an older delayed transcript to release the guard (`tests/voice/test_gateway.py`).
- **Confirm limit (C).** At most two read-back prompts per draft version (one prompt is one agent turn; repeats inside a turn count once). The third `prepare_confirmation` returns `tap_only`, an empty `readback_text` and a spoken line ("I have read it twice. Please tap Confirm."), the window opens tap-only and the Confirm button stays. A new version resets the count. A committed or superseded version cannot be prepared (gate). A bare "haan" never confirms. Code: `services/core/workflows/confirmation.py` (`prior_prompts`), `services/core/domain/flow_status.py`.
- **Where am I (E).** `where_am_i(phase, version, language)` (Python, spoken on resume) and `copy.whereAmI` (web `StatusLine`, shown on the technician job screen) give the same sentence: drafting, waiting for the manager, approved, read-back ready, waiting for confirmation, saved, closed, each with the version, in three languages.

## Scenario table

Status: **T** tested here, **E** already covered by an earlier test (named), **M** model behaviour, not testable without Gemini (see "Not covered").

| # | Scenario | What the agent or server should do | Test | Status |
|---|---|---|---|---|
| 1 | Ops creates a work order, assigns or leaves it in the pool, technician claims | Idempotent post, atomic claim, version-fenced assign | `tests/integrity/test_dispatch_and_hierarchy.py` | E |
| 2 | Voice session starts, no draft | Fresh-job greeting | `test_a_job_with_no_draft_resumes_as_a_fresh_job` | T |
| 3 | Drafting, validation | Patch with expected_version, rules run | `tests/integrity/test_apply_patch.py` | E |
| 4 | No approval needed, commit | No manager, no approval row, outbox row | `test_covered_under_cap_request_commits_with_no_manager_at_all` | T |
| 5 | Approval needed | Read-back refused until approved | `test_a_draft_that_needs_a_manager_cannot_be_read_back_until_it_is_approved` | T |
| 6 | Manager approves, rejects, two approvals at once, stale approval | Exact version and hash, one decision | `tests/integrity/test_approval_sync.py` (s1, s4, s6, s7) | E |
| 7 | Reject, then corrected version | Old version stays dead, new request | `test_rejection_then_a_corrected_version_asks_again...` | T |
| 8 | Correction after approval | Approval and window void, old card stale | `test_s5_correction_voids_the_approval...`, `test_patch_supersedes_approval_and_window` | E |
| 9 | Read-back, confirm by voice and by tap | Server text, arms after playback, one fresh utterance | `tests/voice/test_reducer_confirmation.py`, `test_browser_exact_approval_readback_tap_and_receipt` | E |
| 10 | Third read-back of one version | Tap only, plain line | `test_third_prompt_for_one_version_is_tap_only_with_a_plain_line` and three siblings | T |
| 11 | Tap on a tap-only window | Commits | `test_the_tap_only_window_still_confirms_by_tap` | T |
| 12 | Commit, ERP outbox, receipt, retry | One transaction, same receipt on retry | `test_hero_commit_and_idempotent_retry`, `tests/erp` | E |
| 13 | Cancellation with compensation, completion, credit note | Own draft kinds | `tests/integrity/test_m3_cancellation.py`, `test_m4_lifecycle.py` | E |
| 14 | Kill the socket: drafting | Status line, wait, no validate | `test_resume_while_drafting_says_the_status_and_does_not_start_a_read_back` | T |
| 15 | Kill: waiting for manager | Status line, silent wait | `test_resume_waiting_for_the_manager_waits` | T |
| 16 | Kill: approved | Says approved, reads back only on "go on" | `test_resume_after_approval_does_not_read_back_by_itself` | T |
| 17 | Kill: window open, or armed | Window closed, old nonce cannot commit, no "haan confirm" | `test_resume_with_an_open_window...`, `test_killed_while_armed_...` | T |
| 18 | Kill: after commit | "Already authorised", no confirm | `test_killed_after_the_commit_resume_never_asks_to_confirm` | T |
| 19 | Kill in each manager phase (loop) | No read-back started | `test_killed_in_each_manager_phase_resume_does_not_start_a_read_back` | T |
| 20 | Reconnect (renewal) in a read-back phase | Does not restart the read-back | `test_reconnect_in_a_read_back_phase_does_not_restart_it` | T |
| 21 | Reducer after resume | Starts from the stored phase | `test_a_resume_in_the_approved_phase_...`, `..._waiting_for_the_manager_keeps_that_phase` | T |
| 22 | Filler ("umm"), bare "haan", "ji", "okay", "avunu" | Not a confirmation | `test_nothing_but_a_clear_confirmation_commits` (15 phrases) | T |
| 23 | "nahi nahi", "cancel karo", "wapas jao" in the window | Window closes, nothing commits, must read back again | `test_a_non_confirmation_closes_the_window_...` | T |
| 24 | "haan par ek kilo aur", "haan confirm nahi" | Not a confirmation | same parametrized test | T |
| 25 | Two confirmations in one breath, two utterances | One commit at most, second closes window | `test_confirm_said_twice...`, `test_two_utterances_in_a_row...` | T |
| 26 | Silence | Window expires, nothing commits | `test_silence_lets_the_window_expire...` | T |
| 27 | Utterance after commit, tap without window | Ignored | `test_confirm_after_commit_is_ignored`, `test_a_tap_with_no_window_does_nothing` | T |
| 28 | Speech while a tool runs, patch during window | Never confirms, window void | `test_speech_while_a_tool_runs...`, `test_a_patch_during_the_window_voids_it` | T |
| 29 | Commit rejected | Window gone, no new confirm | `test_a_rejected_commit_returns_to_the_phase_before...` | T |
| 30 | Numbers in words or digits, quantity conflict | Magnitude and spoken-quantity checks | `tests/voice/test_numbers.py`, `test_spoken_quantity.py` | E |
| 31 | Wrong language mid-sentence, two items in one breath, contradictory repeats | Model understanding; each material patch is a new version and a read-back follows | `docs/voice-accuracy.md` runs | M |
| 32 | The draft view's reasons | Findings in the view; none for committed drafts | `tests/integrity/test_approval_need_in_view.py` | T |
| 33 | Screens | No-approval line, reasons, where-am-i in en, hi-en, te-en | `apps/web/src/components/tech/FlowLines.test.tsx` | T |
| 34 | Cancel proposal without a read-back window | One conditional reducer instruction requests current-version `prepare_confirmation`; an open window and unrelated tools do not trigger it | `tests/voice/test_reducer_rescue.py` | T |
| 35 | Manager never answers | After 30 minutes, pause voice, keep approval pending, tell technician to check the manager or office and resume | `tests/voice/test_reducer_idle.py`, `apps/web/src/components/tech/RecoveryCard.test.tsx` | T |
| 36 | Live stock refresh | OIDC worker route refreshes the mirror; rule availability is capped by live and local stock; stale cache is ignored and unavailable stock fails closed | `tests/erp/test_stock_refresh_route.py`, `tests/integrity/test_stock_mirror.py`, `tests/voice/test_tools_pg.py` | T |
| 37 | Approval refused above client limit | Blocking client cap takes priority over manager warnings; no sent/waiting claim without a successful request; blocked resume uses current findings | `tests/voice/test_tools_pg.py`, `test_reducer_rescue.py`; [targeted live evidence](../eval/rehearsal/results/ravi-approval-2026-12-05.md) | T, M |
| 38 | Gas type confirmed without weight | With captured speech, a gas-type yes cannot supply a weight; ask before adding gas | `tests/voice/test_spoken_quantity.py`, `test_tools_pg.py`; same targeted live evidence | T, M |
| 39 | The ERP refuses to reserve a part after FieldSure committed (stock short, Sales Order line missing) | The delivery goes FAILED. The technician screen and the agent say the office could not reserve the part and the part is not held, never "synced". Completion is refused (`ILLEGAL_STATE`). Ops sees the error and the next step on the job. After Ops fixes the cause and retries, the delivery syncs and completion works again | `tests/integrity/test_erp_refusal.py`, `tests/voice/test_resume_continuity.py`, `SavedView.test.tsx`, `ErpDeliveryPanel.test.tsx` | T |
| 40 | A depot part is collected | One tap on Collected (or the voice tool `confirm_pickup`, same fences) moves stock and the reservation from the depot to the technician's van, advances `dispatched_qty`, bumps the job version and queues one `pickup` outbox row. A second tap replays. Completion of an uncollected depot part is refused; after pick-up it issues from the van. A collected part cannot be cancelled | `tests/integrity/test_s1c_pickup.py`, `tests/erp/test_s1c_transfer.py`, `tests/voice/test_pickup_note.py`, `SavedView.test.tsx` | T |
| 41 | Someone asks what happened on a job | `GET /v1/jobs/{wo}/timeline` returns one ordered history from existing tables and writes nothing. Ops get no manager name or note, a technician gets no raw ERP error, another technician gets 404, and `audience=customer` returns only fixed-wording milestones. | `tests/unit/test_timeline.py`, `tests/integrity/test_job_timeline.py` | T |
| 41 | A part has to be ordered (procurement) | Saving the order marks the line `requested` with a lead-time range (the part's default, else 2 to 3 days) and queues a `procurement` outbox row; the worker creates one purchase-type Material Request per line, and the ERP Purchase Receipt (or an Ops tap) moves it to `received`. Until then the job shows "Waiting for part" and completion is refused with a plain reason. Cost to the company is shown to the manager, and above `PROCUREMENT_COST_LIMIT_PAISE` rule R12 adds a manager approval. A requested part can be cancelled; an ordered or received one cannot be cancelled by voice | `tests/integrity/test_s1b_procurement.py`, `tests/unit/test_procurement.py`, `tests/erp/test_s1b_procurement.py`, `tests/voice/test_waiting_note.py`, `PartsToOrder.test.tsx` | T |
| 42 | A part is needed in a larger quantity than the van holds | The model gives the whole quantity and no source. The server splits it van first, then depot, then procurement, one line per portion, and the read-back says per source how many come from where and what waits. Approval binds to every portion; stock, caps, pick-up, order state and cancellation work per portion. Naming a source keeps one line; the same part and source twice, or a total above the part limit, is refused | `tests/integrity/test_s1d_split.py`, `tests/unit/test_split.py`, `tests/unit/test_split_rules.py`, `Basket.test.tsx` | T |
| 42 | The job is completed and invoiced | Completion fixes the invoice terms in the outbox row at commit: mode (`INVOICE_MODE`, default `finance_review`), 18 percent GST (`GST_RATE_BP`) as one server-computed tax line in integer paise, the client's GSTIN and place of supply. In `finance_review` the worker creates the Sales Invoice as a draft; Ops reviews it and submits (an outbox row), a manager never does. In `auto` it is submitted at once. The job and receipt show not invoiced, draft pending review, invoiced, paid or overdue, read from the ERP by the worker every 60 seconds. A credit note is refused while the invoice is a draft | `tests/integrity/test_s5_invoice.py`, `tests/unit/test_invoice.py`, `tests/erp/test_s5_invoice.py`, `InvoiceReviewPanel.test.tsx`, `InvoiceStatus.test.tsx` | T |
| 42 | The job is done and the customer signs | The assigned technician saves work notes (at most 2000 characters) and up to 3 before and 3 after photos, then records the customer's name and a drawn or typed signature. Every write carries the report version; a stale one is refused with `STALE_VERSION`. The sign-off is data: the work order status and version, drafts and approvals do not change. After it the report is closed to notes and photos. Ops can make a customer link (1 to 720 hours, token shown once, hash stored) and withdraw it; the link shows only the customer-safe timeline milestones and the report fields in design section 17 (CR40) |

## Root causes

**A. "No approval request, job in progress".** Not a lost event. `needs_manager` is true only for warn findings: R05 (coverage unknown), R06 (repeat repair within 90 days), R08 (over the technician cap), R10 (completion differs). A covered, non-repeat, under-cap draft goes straight to read-back. Independently, `GET /v1/drafts/{id}` returned `findings: []` always (the model comment said "arrive with M2"), so the technician screen could never name a reason and the Ops card never said "no approval". Fixed in `workflows/views.py`.

**B. "haan confirm" on every resume.** Four things, all in the resume turn and its state: (1) the first turn for a drafting job asked to "validate", and `prepare_confirmation` is legal in DRAFTING, so a validated no-manager draft went to read-back each time; (2) for an approved draft the first turn said to call `prepare_confirmation` "immediately"; (3) a window opened by the dead socket stayed open in Postgres up to 120 s, so the phase read READING_BACK and matched no resume branch; (4) the new reducer started at DRAFTING regardless of the stored phase. I could not reproduce the live model's wording (no live run), but the instructions above were deterministic causes.

**C. Too many prompts.** `MAX_READBACK_TRIES` limited only failed read-backs inside one socket. Nothing counted prompts per version across sockets. Now counted in Postgres from `confirmations` (no schema change).

## Measured delays

Local Core and Postgres 16, 20 runs of "technician requests approval" (script kept outside the repo):

| Step | Median | Max |
|---|---|---|
| request_approval commit to NOTIFY received by the listener | 0.1 ms | 0.3 ms |
| commit to the manager's pending list containing it | 7.7 ms | 10.7 ms |

The manager screen reloads on each SSE event and on a 60 s timer (`useLiveTick`), so a lost event costs at most 60 s. Scoping: a technician with a `manager_id` is visible only to that manager; with none, every manager sees the request. SSE fan-out and Cloud Run were not measured (staging not touched).

## Not covered

- The original audit used no live Gemini runs. Rows 34 to 36 have since been deployed; fake-ERP stock refresh has HTTP smoke evidence, while the cancel nudge and full acceptance still need live checks. The later Ravi investigation live-checked client-cap status/resume and a valid approval request (rows 37 and 38), with speech failures recorded. Keep the three clean full rehearsals open.
- Rows 22 to 31: the reducer and server rules are tested, but whether Gemini transcribes a phrase correctly is the voice-accuracy harness' job.
- The extra "Confirm" card on a tap-only window uses the existing read-back card; no new screen.
- `docs/api.md` documents the stock-refresh route, `STOCK_UNAVAILABLE`, and the additive manager-timeout reason. `findings` was already documented on the draft view; `tap_only` and `say_aloud` remain tool-reply fields.
- Two items in one breath and wrong-language mid-sentence depend on the model's patch calls; the server guarantee is that every patch is versioned and read back.
