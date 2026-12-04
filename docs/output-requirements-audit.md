# Audit: exception handling, latency and the action view (5 Dec 2026)

Two items of the "demonstration must include" list in `docs/problem-statement.md`:
1. How the workflow handles an exception or uncertain input, including where human involvement is required.
2. Visible response latency and a view of the actions the agent took.

This is what the code does today (read from main at `7f8e238`), what is missing, and what to build. Every number below comes from a grep of the code, not from memory.

## 1. What is recorded and shown today

### The event stream (`services/core/domain/events.py`, frozen)
Sixteen event names are defined. Emit sites in `services/` (excluding the enum):

| Event | Emitted? | Shown on the Ops trace? |
|---|---|---|
| draft.patched, rules.evaluated, approval.requested, approval.decided, approval.superseded, confirmation.window, commit.done, commit.rejected, cancellation.fyi, erp.sync, report.ready, work_order.assigned | yes | yes, as a plain sentence (`apps/web/src/core/trace.ts`) |
| **voice.interrupted** | **never** | has a sentence, but no event ever arrives |
| **confirmation.accepted** | **never** | same |
| **latency.sample** | **never** | same, and `liveRefresh.ts` ignores it |
| **cost.sample** | **never** | same |

So barge-in, the technician's accepted confirmation, latency and cost are not visible anywhere in the product, even though the screen already has words for them.

### The audit trail (`audit_log`, one row per decision)
Written only for: `approval.decided`, `commit.done`, completion, cancellation, and invitation emails. The `usage_meter` table exists and is never written.

### What the agent does that is not recorded or shown
- Each tool call the model makes (`get_job_context`, `apply_draft_patch`, `validate_draft`, `request_approval`, `prepare_confirmation`, `propose_cancellation`, and the rest), with plain-words arguments.
- Each refusal by the server, with its code (`CLARIFY`, `STALE_VERSION`, `ILLEGAL_STATE`, `INSUFFICIENT_STOCK`, `QTY_OUT_OF_RANGE`, cap codes). These are in the voice reply to the model and nowhere else.
- What the agent heard. Finished turns are saved (`GET /v1/jobs/{id}/turns`), and the technician screen shows a short fold, but the Ops trace and the manager card show none of it.
- Uncertainty handling: the spoken-quantity check, the magnitude check, the cut read-back nudge, the idle checks and pause. They work and leave no visible mark.
- The human steps with who and when, except the approval decision row.

Conclusion: **we do not show all the actions the agent took.** We show the server's state changes, not the agent's work.

## 2. Exception and uncertain input

What exists and works:
| Case | Handled by | Human involved |
|---|---|---|
| Repeat repair, spending caps, out of coverage | rules R01 to R11, flagged on the manager card | manager approves or refuses |
| Stale, duplicate, late confirm, stock race | version, hash and lock rules | none needed, refused |
| Ambiguous part name | prompt: name two best matches and ask | technician |
| Quantity that disagrees with the spoken number | `CLARIFY` from the spoken-quantity and magnitude checks (fail open) | technician |
| Unclear speech, third time | prompt: ask for the button | technician taps |
| Silence, dead mic | idle policy: two spoken checks, then pause (branch `voice-resilience`) | technician resumes |

Gaps for the demo:
1. **No visible "uncertain" state.** When the agent is unsure what it heard, the screen shows nothing different. A judge cannot see an exception being handled.
2. **No visible "needs a human because ..." line on the technician screen.** The reason (R06 repeat repair, cap exceeded) is on the manager card and spoken once, but the technician sees only a timer.
3. **No fallback when the manager does not answer** beyond the 30 minute limit. There is no escalation target in the product.
4. **Noise:** safe but costly. The technician's own "haan confirm" was understood 1 time in 5 mixed clips in the noise test (`docs/voice-resilience.md`).

## 3. Latency
- Measured only by the rehearsal harness: median 1.8 s end of speech to first agent audio (n 17). Not measured in the product.
- Nothing on screen. `latency.sample` exists but nothing sends it.

## 4. What to build (in order)
1. **Measure latency in the product.** The voice gateway stamps end of speech and first audio out, per turn, and sends `latency.sample` (an existing event, no change request) with milliseconds. Show it three ways: a small badge on the technician screen after each reply, the last and median values on the Ops screen, and in the 90 second demo script. Report p50 and p90, never a best case.
2. **An action timeline per work order, "what the agent did".** One row per step, in plain words, with the time:
   - heard (short text, language, and a cue when the number was uncertain)
   - tool call (what the agent asked the server to do)
   - server decision (allowed, or refused with the reason in plain words)
   - human step (manager asked, decided, who, how long it took)
   - confirmation, commit, ERP sync, receipt
   Store each step in `audit_log` (existing table, `detail` jsonb, no schema change) in the same transaction as the change, and publish it on the stream. A new event name and a read endpoint touch frozen files (`events.py`, `docs/api.md`): write the change request first.
3. **Uncertain and exception states on screen.** A "not sure I heard that" state with the heard text and the number highlighted; a "needs a human" card on the technician screen that names the reason and who is asked; a clear banner for blocked cases (stale, duplicate, out of stock) with the server's reason.
4. **Scripted exception run for the demo.** Five cases in order, each with a visible marker: ambiguous part, quantity conflict, noise with a repeat, repeat repair needing the manager, and a blocked duplicate. Each must leave a row in the action timeline.
5. **Escalation when the manager does not answer** (decision for the owner): a second manager or Ops, after a stated time.
6. **Write `usage_meter` or the unit-economics usage log into the Ops view** so cost per transaction is visible next to latency (branch `unit-economics` logs it, not yet shown).

## 5. Done when
- A judge watching the Ops screen for one transaction sees every step in section 4, item 2, in order, with times.
- The technician sees a latency badge, an uncertain state and a human-needed reason.
- The five scripted exception cases each show a row and a marker, verified by a test and by one live rehearsal run.
- `docs/problem-statement.md` section 2 rows "Exception handling", "Workflow visibility" and "Visible latency and action view" can be marked Met with this evidence.
