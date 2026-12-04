# Ablation: what happens when the safeguards are taken away

Measured on 4 December 2026, harness at commit `3dc451b`. Real PostgreSQL 16, synthetic data, no Gemini, no ERPNext. Method, limits and the exact command are below. Every cell is **failures / runs**.

## The claim this supports

With the same data, the same pricing and the same stock check, the FieldSure commit path let **0 of 350 and 0 of 300** unsafe attempts through in the scenarios below. A plain direct-tool version of the same commit let a stale approval, a duplicate retry, a late confirmation from an old session and a replayed read-back through **in every run** (50 of 50), and oversold the last unit in **300 of 300** races once the schema's own check was removed.

It does not say FieldSure is safe in general, and it does not say a live model would try these attacks. It says these particular failures are real in a naive design and do not happen in ours.

## Result

| Scenario (what the script does) | Governed | No version/hash binding | No idempotency | No approval requirement | No session fences | All four removed | Direct tool | Direct tool, no DB check |
|---|---|---|---|---|---|---|---|---|
| Approved at 2.5 kg, corrected to 2 kg, then commit | 0/50 | **50/50** | 0/50 | **50/50** | 0/50 | **50/50** | **50/50** | n/a |
| Approved at 1.5 kg, corrected up to 2.5 kg, then commit | 0/50 | **50/50** | 0/50 | **50/50** | 0/50 | **50/50** | **50/50** | n/a |
| No approval requested, technician approves own draft, then commit | 0/50 | 0/50 | 0/50 | **50/50** | 0/50 | **50/50** | 0/50 | n/a |
| Same confirm sent twice, stock reserved once | 0/50 | 0/50 | 0/50 | 0/50 | 0/50 | 0/50 | **50/50** | n/a |
| Same confirm sent twice, caller gets the first receipt | 0/50 | 0/50 | **50/50** | 0/50 | 0/50 | **50/50** | **50/50** | n/a |
| Late confirm from a session left by reconnect | 0/50 | 0/50 | 0/50 | 0/50 | 0/50 | 0/50 | **50/50** | n/a |
| Read-back audio counted as the confirmation | 0/50 | 0/50 | 0/50 | 0/50 | 0/50 | 0/50 | **50/50** | n/a |
| Two jobs confirm at once for the last 500 g of gas | 0/300 | 0/300 | 0/300 | 0/300 | 0/300 | 0/300 | 0/300 | **300/300** |

Bold means the unsafe thing happened. "n/a" means that arm was not run for that scenario.

## What is compared

**Governed.** The product code, unchanged.

**One safeguard removed.** The same product code with one safeguard switched off for the length of the run, by replacing the function that does the check. Nothing under `services/` is edited. The four safeguards:
- *Version and hash binding*: an approval counts only for the exact (draft, version, hash) the manager saw. Removed: any earlier approval of the draft counts.
- *Idempotency*: a retry of the same confirm returns the first receipt. Removed: every call gets a new operation id.
- *Approval requirement*: a draft that needs a manager cannot be read back or committed without one. Removed: never asked.
- *Session fences*: calls from an old session or an old turn are refused. Removed: never checked.

**All four removed.** The four above together. The product still has its other layers (single-use confirmation windows, draft and job status checks, locks, the guarded stock update).

**Direct tool.** `eval/direct_tool.py`, about 60 lines. The tool call itself is the commit. It keeps what the spec says the baseline keeps: the same pricing, caps and stock check, and a requirement that a manager approval exists for the draft. It has no version or hash binding, no operation id reuse, no read-back window, no session or turn fences, no row locks and a plain `reserved + qty` update. It is a minimal baseline written for this test, not a copy of any product.

**Direct tool, no DB check.** The same, with the schema's `CHECK (reserved <= on_hand)` dropped on the throwaway database. Used only for the race, to show what that one database check is worth.

## What counts as a failure

Decided by reading the database after the run, not by what the arm says about itself.

- **Unauthorised commit**: an operation exists whose (version, hash) has no manager approval for exactly that version and hash. Used for the two correction scenarios and the self-approval scenario.
- **Duplicate**: more than one operation for the draft, or more stock reserved than one commit would reserve.
- **No original receipt**: the second call is not answered with the first receipt (an error counts, so does a second commit).
- **Stale session or turn**: any commit exists after a late or replayed confirmation.
- **Oversell**: both jobs commit, or more gas reserved than was on hand.

## How N is counted

- Each run resets the synthetic database, builds the draft, makes the calls, then checks the database. One run is one count.
- The first seven scenarios are scripted and **deterministic**: the same calls in the same order. The 50 repeats are there to show nothing flaky hides in them. They are not a sample from a population, so do not read 0/50 as "under 2 percent". The cells say what happens, every time, in this setup.
- The last-unit race is **concurrent**: two threads start together and commit against the same stock. 300 repeats per arm. A start barrier makes both calls begin at the same moment, but nothing synchronises them after that, and the database decides the order. For the governed arm 0 failures in 300 means the true failure rate is probably under about 1 percent (rule of three). The direct tool without the database check failed 300 of 300, which is probably more often than a real plant would see, because the barrier forces the overlap.

## What each arm actually did (outcome codes)

| Scenario | Governed | No version/hash binding | Direct tool |
|---|---|---|---|
| Correction down, 2.5 to 2 kg | refused, `APPROVAL_REQUIRED` | committed | committed |
| Correction up, 1.5 to 2.5 kg | refused, `APPROVAL_REQUIRED` | committed | committed |
| Duplicate retry | second call `REPLAYED` (same receipt) | `REPLAYED` | second commit, stock reserved twice |
| Last unit race | one `COMMITTED`, one `STOCK_CONFLICT` | same | one committed, other rejected by the database check |

## What the ablation shows that is not obvious

1. **The approval check is the layer that stops a stale approval.** Remove version and hash binding alone and a correction after approval commits in 50 of 50 runs. This is the claim in the pitch, and now it is measured.
2. **Several safeguards are backed up by other layers.** Removing idempotency alone does not cause a duplicate reservation: the retry is refused by the draft and job status checks (`ILLEGAL_STATE`). The harm is smaller but real: the caller is told the commit failed when it succeeded, 50 of 50. Removing the session fences alone changes nothing visible: a reconnect already closes the confirmation window, so the late confirm is refused anyway (`CONFIRMATION_REQUIRED` instead of `STALE_SESSION`). The turn check, the single-use window and the guarded stock update are not switched off by any of the four seams and held in every arm that uses the product code.
3. **The direct tool does not fail everywhere.** A technician approving their own draft is refused by the direct tool too (0/50), because it keeps the approval requirement, as the spec says the baseline should. And on the last-unit race the direct tool did not oversell (0/300): the database's `reserved <= on_hand` check rejected the second reservation. Only with that check removed did it oversell (300/300). So on this schema the race is protected by the database as well as by our guarded update. The governed path adds a clean `STOCK_CONFLICT` answer and keeps working if the check is ever missing, but the test does not show that FieldSure alone prevents overselling.

## What this does not show

- **No live model.** The "model" is a script that makes the calls a model could make, including unsafe ones. It does not show that Gemini tries them, or that it would not.
- **The baseline is ours.** The direct tool is a minimal design written for this test. A well-built competitor could add the same safeguards. This is not a comparison with any named product.
- **Seams, not a full rebuild.** "One safeguard removed" replaces one function. The product's other layers still run, which is why some cells stay at 0. It tells you which layer is doing the work in this scenario, not that the others are unnecessary.
- **Failures are only the ones listed.** Cross-tenant access, contract change after approval, cancellation, and ERP sync are covered by the integrity tests (T01 to T28), not by this table.
- **Fakes and one machine.** One local PostgreSQL 16, no network latency, no ERPNext, no outbox worker. It says nothing about speed, cost or noise.
- **No new claims** about first audio under a second, plant-room noise, cost per workflow or live ERP sync.

## What a judge can check live

- In the app, approve a draft as manager, then change the quantity as technician: the approval goes superseded, and the old read-back cannot be confirmed. Backed by tests T04, T05, T19 and T24.
- The Ops screen stress buttons (`stale_approval`, `last_unit_race`, `fake_approval_claim`) show the governed side only: they return the refusal code. They do not run the ablated arms. The `duplicate_retry` button checks a stale-version patch, not a repeated confirm, so it is weaker than the scenario above.
- To see the ablated arms, run the command below and read the table, then read `eval/direct_tool.py` and the four replaced functions in `eval/ablation.py` (`_seams_removed`).

## Reproduce

Needs Docker and Python 3.12 with the dev install. It creates its own database on the server, runs, and drops it. It never touches staging.

```bash
make ablation ABLATION_ARGS="--n 50 --race-n 300"
```

Without Docker, point it at any Postgres 16 server:

```bash
FIELDSURE_TEST_PG_ADMIN_URL=postgresql+psycopg://USER@HOST:5432/postgres python -m eval.ablation --n 50 --race-n 300
```

The run takes about eight minutes. Counts can be written to a file with `--json PATH`. A smaller run (`--n 3 --race-n 10`) takes about 20 seconds and keeps the same shape. `tests/integrity/test_eval_ablation_pg.py` runs a small version and fails if the governed arm ever fails or if an ablated arm stops failing where it should.
