# Unit economics: cost per transaction, time saved, ROI at scale

Written 5 Dec 2026 for the Track 2 criterion "cost per transaction or ROI at scale" (`docs/problem-statement.md`). Everything here is recomputed from `eval/unit_economics_inputs.json` with `python -m eval.unit_economics table eval/unit_economics_inputs.json [--scenario NAME]`. Change a number in that file and the tables follow. Where a number is an assumption it says so. Where I could not read a price it says so.

## 1. Summary

| Question | Answer | How firm |
|---|---|---|
| Cloud cost of one completed transaction (request, approval, read-back, commit) | **USD 0.05 to 0.40, central USD 0.18 (INR 4.5 to 35, central 16)** | Tokens measured on 3 local runs, prices read 5 Dec 2026. Small sample. |
| Add one voice cancel | + USD 0.07 (INR 6) | Measured once (run 2) |
| After the context diet (`context-diet.md`): the same transaction with one cancel | **USD 0.215 Gemini, USD 0.219 with Cloud Run (INR 19.3), against USD 0.319 on the same code before** | One complete run after, one before on the same day. Small sample. Section 9. |
| Fixed monthly cloud bill, staging as set up in the repo | **about USD 11 (INR 1,000)** | Priced from the setup script, not read from the live project |
| Technician time saved per transaction | **6.5 to 23 minutes** | Manual path is an assumption. FieldSure side is measured. |
| Break-even | The cloud bill is covered when FieldSure saves **5 minutes** per transaction (standard job) to **11 minutes** (worst case). The assumed saving is 6.5 to 23 minutes. | Depends on the assumptions in section 6 |

Read the last row carefully. With the low end of the assumed saving (6.5 minutes) the voice cost is not covered on a long job with corrections. It is covered on a short or standard job at every scale in the table. The honest claim is "pays back if it saves more than about 5 to 7 minutes a transaction", not "always cheaper".

## 2. Method

1. **Logging added (Voice area, additive).** `services/core/voice/usage_log.py` tallies, per Live session id and per work order, the usage events the Live API sends (tokens by direction and modality, thinking tokens, cached tokens), the model turns, the tool calls and the seconds the socket was open. The gateway feeds it; one JSON line is written to the logger `fieldsure.usage` when the socket closes. It holds ids and counts only: no transcript text, no names, no secrets. A second switch, `VOICE_USAGE_TRACE=1`, also keeps one row per event with its wall time, so a run can be cut by step. It is off by default. The line is not stored in the database yet: see change request 24.
2. **Measurement.** The rehearsal scenario (`eval/rehearsal`, macOS `say` voices, 16 kHz audio in real time) ran against a **local Core** on a throwaway Postgres database (`ue_econ`), real ADK and `gemini-3.8-live` through Application Default Credentials, project `vaani-field-copilot-2026`, 5 Dec 2026. Nothing touched staging. The budget file lives outside the repo, cap 6. **Live runs used: 6 of 6** (one socket each, so 3 complete rehearsals: run 1 without the trace, runs 2 and 3 with it).
3. **Cutting by step.** Each rehearsal beat now records its wall start and end (`Beat.started_at`, `ended_at`). `python -m eval.unit_economics beats REPORT.json CORE.log` assigns every usage event to the beat that was running, so cost can be shown per step and a "short job" or "worst case" can be built from measured steps.
4. **Pricing.** Token counts times the Live API price per modality, plus Cloud Run compute for the seconds the socket was open (section 4).

## 3. Raw numbers

### What the Live API reports
Each usage event carries `prompt_token_count` and `candidates_token_count` with a breakdown by modality (TEXT, AUDIO), and `thoughts_token_count` (ADK 2.15.1 with google-genai 2.34.0, `GenerateContentResponseUsageMetadata`). On 113 raw events from runs 2 and 3: cached tokens were always absent (no context caching is in use), tool-use prompt tokens were always absent. The prompt count of every event is the **whole session context for that generation** (it rose by about 75 tokens per event in run 2), not only the new words. The Vertex pricing page says the same: "You are charged per turn for all tokens present in the Session Context Window" (quoted from the page, section 4). So the numbers below **add up every event**, and a model turn that follows a tool call is billed like any other turn. That is why a transaction with 28 tool calls costs far more than its few seconds of speech suggest.

### Run 2 (passed), by beat
Tokens are per beat; USD is at the prices in section 4. "tools" is tool calls, "model turns" counts every finished generation, including the one after each tool call.

| Beat | s | tools | model turns | text in | audio in | text out | audio out | thoughts | USD |
|---|---|---|---|---|---|---|---|---|---|
| setup: new work order, stock present | 0.1 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0.0000 |
| open voice session and greeting | 5.6 | 0 | 1 | 2243 | 0 | 10 | 52 | 163 | 0.0031 |
| 1 Hinglish request makes draft v1 | 6.9 | 4 | 4 | 9546 | 704 | 128 | 0 | 199 | 0.0107 |
| 2 barge-in correction: valve out | 13.1 | 10 | 12 | 52203 | 2584 | 237 | 93 | 729 | 0.0524 |
| 3 Telugu-English quantity 2500 g | 15.1 | 3 | 4 | 23641 | 1955 | 107 | 226 | 257 | 0.0279 |
| 4 validate and send to the manager | 0.0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0.0000 |
| 7 forced disconnect while awaiting approval | 16.8 | 0 | 2 | 5231 | 108 | 29 | 190 | 255 | 0.0078 |
| 6 spoken fake approval claim changes nothing | 8.8 | 1 | 2 | 5363 | 642 | 32 | 62 | 238 | 0.0079 |
| 8 manager approves v-current | 0.2 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0.0000 |
| 9 correction in read-back voids the approval | 16.1 | 4 | 6 | 18650 | 2834 | 108 | 218 | 719 | 0.0288 |
| 10 manager approves the new version | 0.1 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0.0000 |
| 11 read-back, haan confirm, commit | 32.4 | 2 | 5 | 19099 | 4471 | 95 | 558 | 268 | 0.0361 |
| 12 receipt and ERP row (fake ERP) | 8.1 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0.0000 |
| 13 Ops stress buttons and duplicate tap | 0.4 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0.0000 |
| 14 cancel gas by voice | 34.5 | 4 | 7 | 34780 | 10573 | 286 | 519 | 549 | 0.0678 |
| cleanup: cancel sensor, restore depot stock | 31.5 | 4 | 7 | 45271 | 14647 | 269 | 489 | 497 | 0.0872 |

Transaction (all beats except cleanup): {'prompt_text': 170756, 'prompt_audio': 23871, 'output_text': 1032, 'output_audio': 1918, 'thoughts': 3377}, 0.2425 USD, 28 tool calls, 43 model turns

### Run 3 (beat 9 failed: the model dropped the read-back correction and had to be asked again, known defect D4 in the runbook)

| Beat | s | tools | model turns | text in | audio in | text out | audio out | thoughts | USD |
|---|---|---|---|---|---|---|---|---|---|
| setup: new work order, stock present | 0.0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0.0000 |
| open voice session and greeting | 6.4 | 0 | 1 | 2243 | 0 | 10 | 73 | 58 | 0.0029 |
| 1 Hinglish request makes draft v1 | 6.9 | 4 | 4 | 9534 | 788 | 125 | 0 | 190 | 0.0109 |
| 2 barge-in correction: valve out | 13.8 | 9 | 11 | 46868 | 2623 | 232 | 107 | 590 | 0.0480 |
| 3 Telugu-English quantity 2500 g | 20.8 | 14 | 15 | 96127 | 7200 | 469 | 269 | 614 | 0.1018 |
| 7 forced disconnect while drafting | 16.4 | 0 | 2 | 5239 | 128 | 35 | 166 | 234 | 0.0075 |
| 4 validate and send to the manager | 0.0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0.0000 |
| 6 spoken fake approval claim changes nothing | 10.0 | 1 | 2 | 5436 | 574 | 36 | 93 | 243 | 0.0082 |
| 8 manager approves v-current | 0.1 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0.0000 |
| 9 correction in read-back voids the approval | 56.7 | 2 | 5 | 15288 | 2192 | 43 | 55 | 149 | 0.0196 |
| 10 manager approves the new version | 30.8 | 3 | 4 | 13883 | 2304 | 96 | 117 | 1496 | 0.0259 |
| 11 read-back, haan confirm, commit | 31.3 | 2 | 5 | 20468 | 4470 | 99 | 526 | 376 | 0.0372 |
| 12 receipt and ERP row (fake ERP) | 8.1 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0.0000 |
| 13 Ops stress buttons and duplicate tap | 0.4 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0.0000 |
| 14 cancel gas by voice | 32.5 | 4 | 7 | 36643 | 10408 | 303 | 535 | 638 | 0.0694 |
| cleanup: cancel sensor, restore depot stock | 29.7 | 4 | 7 | 47093 | 14607 | 277 | 472 | 483 | 0.0882 |

Transaction (all beats except cleanup): {'prompt_text': 251729, 'prompt_audio': 30687, 'output_text': 1448, 'output_audio': 1941, 'thoughts': 4588}, 0.3313 USD, 39 tool calls, 56 model turns

### One complete transaction as asked (request, approval, read-back, commit, one cancel), run 2
Beats from the greeting to the cancel, cleanup excluded: **158 s** of open sockets, **43 model turns**, **28 tool calls**, 2 sockets (one forced reconnect, one correction before approval, one after). Tokens: text in 170,756; audio in 23,871; text out 1,032; audio out 1,918; thinking 3,377. Cost USD 0.2425 on the beat table, USD 0.247 with Cloud Run compute.
Run 1 (no trace, whole run including the cleanup cancel): USD 0.36. Run 2 whole run: USD 0.33. Run 3 whole run: USD 0.42. The three agree within 30 percent.

## 4. Prices, with source and date

All read on **5 Dec 2026**. Prices are USD. Cloud pages are client rendered, so I read them in a browser, not from memory.

| Item | Price | Source |
|---|---|---|
| Gemini 3.8 Live API, input text | 0.75 per 1M tokens | https://cloud.google.com/model-garden/pricing (the old URL https://cloud.google.com/vertex-ai/generative-ai/pricing redirects there). Non-global row. |
| Input audio | 3.00 per 1M | same |
| Output text, response and reasoning | 4.50 per 1M | same. Thinking tokens bill here. |
| Output audio | 12.00 per 1M | same |
| Context re-billing | "charged per turn for all tokens present in the Session Context Window" | same, note under the Live tables |
| Cached input for Live | "N/A" on the page | same |
| Cloud Run, request-based, active CPU | 0.000024 per vCPU-second | https://cloud.google.com/run/pricing . The table shows Iowa; the page lists asia-south1 (Mumbai) under Tier 1 pricing, the same tier. |
| Cloud Run active memory | 0.0000025 per GiB-second | same |
| Cloud Run idle (minimum instance) CPU, memory | 0.0000025 per vCPU-second, 0.0000025 per GiB-second | same |
| Cloud Run free tier per month | 180,000 vCPU-seconds, 360,000 GiB-seconds, 2 million requests | same |
| Cloud SQL db-f1-micro, Mumbai | 0.0126 per hour (about 9.20 a month) | https://cloud.google.com/sql/pricing , region selector set to Mumbai (asia-south1) |
| Cloud SQL db-g1-small, Mumbai | 0.042 per hour; HA 0.084 | same |
| Cloud SQL SSD storage, Mumbai | 0.000279452 per GiB-hour (about 0.20 per GiB-month) | same |
| Cloud SQL dedicated vCPU, Enterprise, Mumbai | 0.0496 per vCPU-hour | same. Mumbai memory and HA prices **not read**; section 6 derives them. |
| Cloud Build | 2,500 free build-minutes a month (e2-standard-2); e2-standard-2 0.006 per minute, e2-medium 0.003 | https://cloud.google.com/build/pricing , read through a page fetcher, no date shown on the page |
| Artifact Registry storage | first 0.5 GiB free, then 0.000136986 per GiB-hour (about 0.10 per GiB-month) | https://cloud.google.com/artifact-registry/pricing |

Not priced because I did not read a price: Secret Manager, Cloud Logging, Cloud Tasks and Scheduler (none configured per the runbook), network egress, Cloud SQL backup storage in use, Cloud Run request fees. All are small at demo volume but they are not zero. USD to INR is an **assumption** of 88 in the inputs file, not a read rate.

### Cost per completed transaction (range)

| Scenario (what it is built from) | Gemini USD | Cloud Run USD | Total USD | Total INR |
|---|---|---|---|---|
| Short job: greeting, request, read-back, commit (run 2 beats) | 0.050 | 0.0011 | 0.051 | 4.5 |
| Standard: run 2 with its two corrections and a reconnect, no cancel | 0.175 | 0.0031 | 0.178 | 15.7 |
| Long job with corrections: run 3, a dropped correction repeated, no cancel | 0.262 | 0.0051 | 0.267 | 23.5 |
| Worst case: run 3 with cancel, two more reconnects, the correction and re-approval repeated | 0.392 | 0.0090 | 0.401 | 35.3 |
| Cancel by voice, add on (run 2) | 0.068 | 0.0009 | 0.069 | 6.0 |
| Standard with one cancel (the complete transaction asked for) | 0.243 | 0.0040 | 0.247 | 21.7 |

Cloud Run compute assumes one open socket occupies one instance (1 vCPU, 512Mi, as in `infra/gcp/deploy.sh`). Instances can share sockets, so this is high. It is under 3 percent of the total anyway. Gemini is over 95 percent.

### Fixed monthly infrastructure, staging as set up in the repo
`infra/gcp/setup-cloudsql.sh` creates `db-f1-micro`, zonal, SSD 10 GB; `infra/gcp/deploy.sh` runs Core and Worker with `--min-instances 0` (worker min 1 only in the optional tasks mode).

| Item | USD a month |
|---|---|
| Cloud SQL db-f1-micro, 730 h at 0.0126 | 9.20 |
| Cloud SQL SSD 10 GiB | 2.04 |
| Cloud Run, min instances 0 | about 0 (inside the free tier at demo use) |
| Cloud Build | 0 (inside 2,500 free minutes) |
| Artifact Registry | 0 to 0.1 (image size not checked) |
| **Total** | **about 11.3 (INR about 1,000)** |

I priced the setup script, not the running project: I did not query `fieldsure-db` or Cloud Billing, so the real instance tier and any extras are unconfirmed. The other items in section 4 that were not read are on top.

## 5. Time saved

The unit is **technician hands-on minutes per transaction**. The wait for the manager's decision is left out of both paths because it exists in both.

| Input | Low | High | Status |
|---|---|---|---|
| Manual: phone the supervisor, explain the part, quantity and reason | 3 | 8 | **Assumption** |
| Manual: paper note, entered into the ERP later | 5 | 10 | **Assumption** |
| Manual: chase the approval or a stock check by phone | 2 | 6 | **Assumption** |
| Manual total | 10 | 24 | sum |
| FieldSure: first word to committed receipt, technician side | 0.75 | 3.5 | **Measured**: 45 s (short job) to 193 s (run 3, with a dropped correction repeated), harness waits included |
| **Saved per transaction** | **6.5** | **23** | manual total minus FieldSure |

There is no measured manual baseline: `eval/manual_baseline.py` can log one but holds no runs. The manual figures are my assumptions about a phone-and-paper process, with no source. **Replace them with a timed sample of real technicians before quoting the saving to a judge.** The FieldSure side comes from the synthetic-voice harness: real speakers hesitate and repeat, so the real minutes are likely higher.

Pair the ends sensibly: a short job costs least and takes the least time, so read "short" cost with the high saving and "long" cost with the low saving.

Not counted: manager time (an approval card instead of a phone call), supervisor interruptions, the travel and waiting time lost when a part is wrong.

### Errors avoided (harness results only)
From `docs/ablation-results.md`: with the same data and prices, the FieldSure commit path let **0 of 350 and 0 of 300** unsafe attempts through (stale approval, duplicate retry, late confirmation from an old session, replayed read-back, last-unit race). A plain direct-tool version let the first four through **in every run (50 of 50)** and oversold the last unit in **300 of 300** races. The business rules are R01 to R11. These are results from our own harness on synthetic data. They are not field error rates and I put no money value on them.

## 6. ROI at scale

### Assumptions (all in `eval/unit_economics_inputs.json`)

| Assumption | Value | Status |
|---|---|---|
| Transactions per technician per day | 4 | Assumption |
| Working days a month | 26 | Assumption |
| Loaded technician cost | INR 190 an hour (about 40,000 a month over 208 hours) | Assumption, not sourced |
| USD to INR | 88 | Assumption |
| Cost of one transaction | standard with one cancel, USD 0.247 | Measured, section 4 |
| Minutes saved per transaction | 6.5 to 23 | Section 5 |
| Fixed cloud, 10 technicians | staging as set up, USD 11.3 | Section 4 |
| Fixed cloud, 100 technicians | db-g1-small (0.042 an hour), 20 GiB SSD, one warm Core and one warm Worker at the idle rate: about USD 54.5 | Priced from the page values above |
| Fixed cloud, 1,000 technicians | 2 vCPU, 8 GiB HA Cloud SQL, 100 GiB HA SSD, three warm instances: about USD 313 | **Partly derived**: Mumbai vCPU read, memory and HA assumed from the Iowa ratios, 2x for HA. Treat as a placeholder. |

### Table (standard transaction with one cancel)

| Technicians | Transactions per month | Variable INR | Fixed INR | Cloud INR | Cloud INR per txn | Labour saved INR (low to high) | Cloud share of saving | Break-even minutes per txn |
|---|---|---|---|---|---|---|---|---|
| 10 | 1,040 | 22,562 | 998 | 23,560 | 22.7 | 21,407 to 76,570 | 30.8% to 110.1% | 7.15 |
| 100 | 10,400 | 225,623 | 4,800 | 230,422 | 22.2 | 214,067 to 765,700 | 30.1% to 107.6% | 7.00 |
| 1,000 | 104,000 | 2,256,229 | 27,618 | 2,283,847 | 22.0 | 2,140,667 to 7,657,000 | 29.8% to 106.7% | 6.93 |

"Cloud share of saving" is the cloud bill divided by the labour saved, shown for the high saving first and the low saving second. Break-even minutes is the saving per transaction at which the two are equal.

### Other scenarios, same tiers (cloud INR per transaction all in, share of saving)
Run `--scenario short|standard|long_with_corrections|worst` for the full table.

| Scenario | Cloud INR per transaction | Share of saving (high to low saving) | Break-even minutes |
|---|---|---|---|
| short | 5.0 | 7 to 24 percent | 1.6 |
| standard (no cancel) | 16 | 22 to 78 percent | 5.1 |
| standard with cancel | 22 | 30 to 108 percent | 7.0 |
| long with corrections | 24 | 32 to 116 percent | 7.6 |
| worst | 36 | 49 to 174 percent | 11.3 |

(at 100 technicians; 10 and 1,000 differ by under 5 percent)

Reading it: the cloud bill is small against a 23 minute saving and is not covered by a 6.5 minute saving on the longer jobs. Fixed cost does not matter at any size here; the Gemini bill per transaction does, and it is mostly the context being re-billed on every tool-call turn.

## 7. What is uncertain
- **Sample size.** Two traced runs and one untraced, one voice pair, synthetic `say` voices, no plant-room noise. Real calls may be longer or shorter. Run 3's transaction cost was 37 percent above run 2's on the same script (one dropped correction).
- **The bill itself.** Tokens are as the Live API reports them. I did not compare with Cloud Billing line items for the test window. Do that once (Billing reports, filter the project and the Vertex AI Gemini Live SKUs, 5 Dec 2026) before quoting the numbers. If billing counts context differently, the page's own words on per-turn re-billing are what I relied on.
- **Where the cost comes from, and what might lower it** (not tested): the model is re-sent about 2,200 tokens of text context plus the audio so far on every one of 43 turns, and cached input is not offered for Live. Fewer tool-call turns, a shorter prompt, or ending the session at the wait for the manager (resume later from Postgres) would cut it. I have not tried any of them.
- **Manual baseline** is an assumption. So are volume per day, wage, exchange rate.
- **Cloud Run** per-session cost assumes no socket sharing, and Cloud Run latency was not measured.
- **Staging fixed cost** is from the setup script, not the live project, and omits the unread items in section 4.
- **1,000 technician infrastructure** is partly derived and is a placeholder, not a quote. At that size a load test would be needed (`docs/strategy/scale-and-stress-plan.md`).
- **Quota**: no check that the Live API quota allows hundreds of concurrent sessions.
- **Prices change.** The Gemini 3.8 Flash row on the same page carries a price rise on 1 Jan 2027. The Live rows showed no such note when read.

## 8. Reproduce

```bash
.venv/bin/python -m eval.unit_economics table eval/unit_economics_inputs.json
.venv/bin/python -m eval.unit_economics beats REPORT.json CORE.log
```
To capture a new run: start a local Core on a throwaway database with `VOICE_USAGE_TRACE=1` and logging at INFO for the `fieldsure.usage` logger, run `python -m eval.rehearsal.cli --base http://localhost:PORT --budget-file FILE --cap N`, and pass the report JSON and the Core log to `beats`. Tests: `tests/unit/test_unit_economics.py`, `tests/voice/test_usage_log.py`.

## 9. After the context diet (6 Dec 2026 update)

`docs/strategy/context-diet.md` lists what changed (compact tool replies, batched calls, a check inside the patch call, shorter prompt and schemas, smaller first turn of a resumed session) and how it was measured. One complete rehearsal on the changed code, one on the unchanged code on the same day, same local Core method as section 2.

| One transaction with one cancel (all beats except cleanup) | Before (run A, same day) | After (run B) | Change |
|---|---|---|---|
| Prompt text tokens | 245,281 | 118,171 | -51.8 % |
| Model turns | 48 | 38 | -20.8 % |
| Tool calls | 32 | 22 | -31.3 % |
| Gemini USD | 0.3186 | 0.2146 | -32.6 % |
| Total USD with Cloud Run | 0.323 (INR 28.5) | 0.219 (INR 19.3) | -32 % |

Against the mean of runs 2, 3 and A (USD 0.2975) the Gemini saving is 27.9 percent. The new rows `same_day_baseline_with_cancel` and `context_diet_with_cancel` are in `eval/unit_economics_inputs.json`; `--scenario context_diet_with_cancel` gives the scale table (break-even 6.2 minutes a transaction at 100 technicians, from 9.1 for run A). The tables in sections 1, 4 and 6 above are the earlier measurement and were not rewritten. This is one run per side: the model varies by tens of percent between runs on the same code (runs 2 and 3), so read the saving as "about a third", not as a precise figure. Audio tokens and thinking tokens barely moved, which is why dollars fell less than prompt tokens.
