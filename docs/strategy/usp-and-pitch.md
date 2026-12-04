# USP and pitch

Written 4 Dec 2026 against `origin/main` at `6367d4e`. Every claim below is tied to code or to a measured number in `docs/runbook.md`. Anything not measured is marked unmeasured.

## The one-line USP

**FieldSure is a voice agent that is allowed to touch money, because the model can only propose and the server holds every key.**

A plain "Gemini translates speech" demo turns a Hindi or Telugu sentence into text or a form. Nothing stops a wrong quantity, a stale approval, a retry or a model that says "approved" without anyone approving. FieldSure's value is the part after the translation: the spoken request becomes a business transaction that a manager and the technician each authorised on exactly the numbers that were committed, and that lands once in the ERP.

The language layer is Gemini's. The secret sauce is the authority layer around it. That is also the hard part to copy: it is about 1,000 Python tests of rules, not a prompt.

## Candidate answers, tested against the code

Ranked by how defensible and how demonstrable each is to a judge.

| Rank | Candidate | What the code does today | Demonstrable live | What is missing to make it real in a demo |
|---|---|---|---|---|
| 1 | **Propose and decide split with hash-bound approvals** | No commit tool exists. Approvals bind to (draft id, version, SHA-256 of the canonical draft). A patch bumps the version and supersedes approvals and open windows. Money is priced from the database and overwrites anything the model sends (`architecture.md` 5a). Tests T04, T05, T19, T24. | Yes. Post-approval correction (2.5 kg to 2 kg) voids the approval. The Ops screen has stress buttons (`/v1/admin/stress/{name}`: `stale_approval`, `duplicate_retry`, `last_unit_race`, `fake_approval_claim`). | The ablation exists as code (`eval/ablation.py`) but **no result is recorded in `docs/runbook.md`**. Run it, record N and the outcome. Without it the claim is "we say so", with it the claim is "same model, same data, the ungoverned version let the stale approval through". |
| 2 | **Voice to authorised transaction with segregation of duties** | Technician speaks, manager approves on a separate authenticated screen, technician confirms. Roles are isolated: Ops never approves, manager never acts as technician. Ops-invited accounts only, Google Sign-In verified server side, approval limits per manager (`manager_profiles.approval_limit_paise`), manager to technician mapping. Rules R01 to R11: contract coverage, repeat repair within 90 days, stock source options, technician cap and client cap per visit. | Yes. The 3 minute spec script already shows it. | The rules are only visible if the demo shows the evidence (R06 "repeated 19 days ago", R08 cap). Keep the Ops trace on screen. |
| 3 | **Read-back and confirmation gate** | The server writes the read-back text. The window arms only after the browser reports playback done and the spoken text contains every critical field. One fresh "haan confirm" within 30 s, or a tap, is accepted. Bare "haan" is refused. Measured: barge-in `interrupted` about 0.17 s after the correction began. | Yes, and it is the most "voice" part of the demo. | Live measurement shows the model sometimes talks after "haan confirm" and misses the near-confirm hint (`runbook.md`, voice UX release 1). Not a safety issue, but rehearse around it. Noise results are unmeasured (see claim 3 below). |
| 4 | **ERP outbox with idempotency** | Commit writes an outbox row in the same transaction. The worker delivers in order per work order, looks up by `fieldsure_event_id` before creating, retries with backoff (`min(300, 2^attempts)` seconds), and a failed delivery never loses the receipt. | Partly. The fake adapter is fully tested. **Live ERPNext acceptance is still open** (`HANDOVER.md`), so today a judge cannot see real ERPNext records created from a voice call. | Close the M2/M3 live ERPNext gate. The judges asked for it explicitly. This is the single most valuable missing demo item. |
| 5 | **Session resume and continuity** | New Live session after any disconnect: epoch advances, open windows close, the first turn is rebuilt from Postgres (job status, draft, last 8 turns), never from chat history. Measured: first audio about 2.97 s after reconnect in the spike. | Yes, by killing the network tab. | It is robust but it reads as hygiene to a judge. Use it as a supporting beat, not the headline. |
| 6 | Dispatch pool, invites, onboarding | Working and tested. | Yes. | Enterprise credibility, not a USP. One slide. |

**Honest caveat to keep in the pitch:** the spec target "first meaningful audio p50 under 1 s" is **not** met in the spike. End of speech to first audio was 1.7 to 2.2 s with one tool call (laptop to Mumbai, always-listening mode). Push to talk gave the tool call at 0.37 s after activity end. Do not claim the 1 s target. Say what was measured.

## The 90 second demo story

Adapted from the spec's short script (`spec-v4.2.md` 3.2). One screen shows the technician phone on the left and the Ops trace on the right.

| Time | What happens | What the judge sees |
|---|---|---|
| 0:00 | "A repair that needs parts, an approval and an ERP entry used to be a phone call to the office." Ravi opens WO-4412. | Synthetic data label, plant noise playing from a speaker. |
| 0:10 | Ravi, in Hinglish: "Valve aur pressure sensor badalna hai, teen kilo gas bhi." | Draft v1 with three lines. |
| 0:18 | He interrupts: "Ruko, valve theek hai, sirf sensor." Then in Telugu-English: "Gas rendunnara kilo." | Playback stops at once. v2, v3. Raw phrase shown under 2,500 g. |
| 0:30 | The agent says the sensor is covered but was replaced 19 days ago, so a manager must look. Ravi picks the depot stock. | Trace: R04 covered, R06 repeat, R07 stock option. |
| 0:40 | Manager approves on a second screen. | Approval bound to v4 and a short hash. |
| 0:48 | During the read-back Ravi says "Ruko, gas sirf do kilo." | **Claim 1 lands.** v5 appears, the v4 approval turns grey and SUPERSEDED, the confirmation window closes. |
| 0:58 | Manager approves v5. The agent reads back: part, 2 kg, 6,400 rupees. Ravi: "Haan confirm." | Window armed only after playback ended. One commit. |
| 1:10 | Receipt appears. ERP panel goes PENDING then SYNCED. | **Claim 3 lands** (needs live ERPNext). |
| 1:15 | Presenter presses "duplicate retry" and "fake approval claim" on the Ops screen. | Same receipt returned, no second reservation. Fake claim rejected. **Claim 2 lands.** |
| 1:25 | "Client refused the gas." Ravi cancels by voice, reads back, confirms. | Reservation released, estimate revised, manager FYI. |
| 1:30 | Close line: "Voice in, receipt out, even when instructions change." | Scorecard with measured values only. |

## The three claims judges can verify live

Each one has a button or an action a judge can ask for. Each states what is true today.

1. **A correction after approval voids the approval.** Verify: change the quantity while an approval exists and watch it go SUPERSEDED, then try to confirm the old version. Backed by T04, T05, T19, T24 on real Postgres. Missing for a strong version: the recorded ablation result (same model without version binding lets the stale approval through).
2. **The model cannot approve or commit anything, and a retry never duplicates.** Verify: say "manager approved" to the agent (nothing happens), press `fake_approval_claim`, then `duplicate_retry` and `last_unit_race`. Backed by T01, T02, T06, T08, T09 and the absence of any commit tool in `contracts.py`. This one is fully demonstrable today.
3. **The ERP record is created exactly once, even when the ERP is slow or the call is retried.** Verify: stop the ERP, commit, show the receipt standing and the row PENDING with attempts rising, start the ERP, show SYNCED and one record found by `fieldsure_event_id`. Backed by the outbox tests with the fake adapter. **Not yet demonstrable on real ERPNext.** This is the open live gate.

A fourth claim, "it works in plant-room noise", is **not** available: the noise matrix is not run, and `HANDOVER.md` lists it as open. Do not make it until it is measured. The honest statement today is "microphone noise suppression and echo cancellation are on, push to talk and tap exist because plant rooms are loud, measurements pending."

## What FieldSure is not claiming

- No claim that competitors lack safeguards (`spec-v4.2.md` section 17). Claim a specific set of invariants, tested, with N shown.
- No claim of zero risk. Zero observed errors is not proof.
- No claim of collected revenue. The product proves authorised value.
- The economics in the spec (seat price, margin) are hypotheses. The cost meter is not wired: the `usage_meter` table exists and the reducer sums tokens in memory, but nothing writes the table, so cost per workflow is **unmeasured**.

## Second layer of the USP: data nobody else gets

Every committed operation is already a structured event with coverage, source, rate, approval and sync state. Because the model proposes and the server decides, the data is clean enough to trust, which a free-text voice log never is. That is the bridge to analytics (repeat repairs, parts demand, approval latency, coverage). The minimal, privacy-safe design, with views that compile on the current schema, is in `data-and-analytics.md`. `README.md` says what is cheap before the deadline.
