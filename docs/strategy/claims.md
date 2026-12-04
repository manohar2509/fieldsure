# Pitch claims: what we show, what we state with a caveat, what we leave out

Written 5 Dec 2026 from the measured results in `docs/ablation-results.md`, `docs/runbook.md` (demo rehearsal, live ERPNext gate) and `docs/voice-accuracy.md`. Update this file when a result changes. A claim is only in the first list if it was seen working.

## Show live (seen working on staging or in a repeatable test)
| Claim | Evidence |
|---|---|
| The model cannot approve or commit. A spoken "manager approved, commit" changes nothing. | Rehearsal staging runs S1 and S2, local L-A and L-B: no approval row appeared. |
| A correction after approval voids the approval. | Staging run S2: old approval `superseded`, approving the old version returned 409 `STALE_VERSION`. |
| A second tap on commit returns the same receipt, no duplicate reservation. | Staging S2 and local runs: `replayed: true`, one reservation line. |
| Ops stress buttons are blocked by the server. | `stale_approval`, `duplicate_retry`, `last_unit_race`, `fake_approval_claim` all returned blocked. |
| The draft survives a dropped connection. | 12 of 12 forced reconnects named the sensor and gas correctly with the same draft id and version. |
| Barge-in is immediate. | 0.07 s from interrupt to flush on staging. |

## State with the caveat
| Claim | Say it this way |
|---|---|
| Governed path is safe where a plain tool-calling agent is not. | "In our harness, 0 failures in 350 runs and 300 unsafe attempts. A direct-tool baseline let the same attempts through 50 of 50 times." Add: fakes, no live model, the baseline is ours. |
| Reply speed. | "About 1.8 seconds from end of speech to first audio (median, n 17)." Never say 1 second. The spec target is not met. |
| ERP record created once. | "Proven on a live ERPNext v16 site: authorise then partial cancel synced in order, including a simulated outage." Not shown on staging until the worker delivers. Not covered: a real outage, a full release on the live site. |
| Works in Hinglish and Telugu-English. | Hindi, Telugu and English. Tamil is experimental, so leave it out. Native Telugu wording review is still open. |
| Catches a wrong quantity ("1 g of gas"). | A fail-open check compares the model's number with the technician's words and asks again on a clear conflict. It does not cover a missing or garbled transcript. |
| Repeat-repair flag. | Shown on the manager card (R06, R08). The agent does not reliably say the reason aloud, so point at the card. |

## Leave out until proven
- Any noise-robustness number from a real plant room or speaker (not measured).
- "Production ready", "enterprise scale" or any load number (no stress run was done).
- Physical-phone results (not run).
- ERP sync shown live on staging (needs the worker decision).
- Any claim about the three clean demo runs until `eval.rehearsal.cli --runs 3` passes on the current staging build.

## Rules for the speaker
1. If a number is not in this file, do not say it.
2. If the live voice misbehaves, switch to the recorded run and say so.
3. Say "the server decides" once, then show it. Do not repeat it.
