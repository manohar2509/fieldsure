# Context diet: fewer tokens per transaction

Written 5 Dec 2026. Goal: cut the tokens one FieldSure transaction sends to Gemini Live without weakening a safety rule. Baseline and method come from `docs/strategy/unit-economics.md`. Every saving below is marked **measured** (usage log, live run) or **estimated** (offline character count). Nothing is claimed that was not measured.

## 1. Where the tokens go (baseline, main at dd9fea9)

Live bills the whole session context again on every model turn. In the 3 baseline runs (unit-economics runs 1 to 3, traced runs 2 and 3 used here) the text prompt tokens split roughly like this:

| Part | Share of billed prompt text | How I know |
|---|---|---|
| System prompt (744 tokens) and 11 tool schemas (about 1,400 tokens), sent on every turn | about 48 percent | 2,150 tokens times 113 model turns (runs 2, 3 and cleanup) is 243k of about 510k |
| Tool replies, carried forward and billed again each later turn | about 31 percent | table below, 159k |
| Everything else: transcripts of speech, injected `[system]` text, the first turn of a session | about 21 percent | remainder |

The offline tool is `python -m eval.context_diet [--trace CORE.log]`. It replays the rehearsal tool sequence through the real voice tools on a throwaway Postgres and prints every reply size. Tokens there are characters divided by 4 (the prompt was 2,977 characters and billed 744 tokens). "Billed" below is the reply size times the number of later model turns in the same Live session, from the usage trace of runs 2 and 3.

### Top consumers (baseline)

| # | What | Est. tokens per reply | Calls in runs 2 and 3 | Tokens billed because of it | What is in it |
|---|---|---|---|---|---|
| 1 | System prompt and 11 tool schemas | 2,150 per turn | every turn | about 243,000 | prompt rules; `apply_draft_patch` 1,350 chars, `propose_completion` 975, `propose_cancellation` 849 are the largest schemas |
| 2 | `apply_draft_patch` reply | 194 | 17 | 41,800 | draft id, 64 character hash, per line `billable`, `rate_paise`, `amount_paise`, `coverage`, then `changed`, `superseded_approvals`, `cancellation: null`, `remaining_total_paise: null`, `allowed_tools` (8 names) |
| 3 | `validate_draft` reply | 303 | 9 | 36,100 | hash, one finding per part and rule (including "covered" info lines), `code: null`, `options: []`, `total_paise`, `allowed_tools`, `say_aloud` |
| 4 | `choose_option` reply | 211 | 7 | 24,700 | the full draft again (same shape as the patch reply) |
| 5 | `get_job_context` reply | 402 | 5 | 20,900 | client id and name, contract id, both money caps, coverage per part, stock rows with warehouse kind and names repeated, null draft fields, `allowed_tools`, `estimate_paise` |
| 6 | `prepare_confirmation` reply | 125 | 9 | 18,000 | the read-back text (58 tokens, must stay exact), hash, `allowed_tools` |
| 7 | `propose_cancellation` reply | 203 | 8 | 15,400 | draft lines with money, hash, the whole cancellation block (reservation ids, line numbers) |
| 8 | `resolve_part` reply | 81 | 7 | 13,500 | candidates with `min_qty` and `max_qty`, empty `message`, `allowed_tools` |
| 9 | `request_approval` reply | 134 | 8 | 13,400 | hash, the findings again as `reasons`, `already_requested`, `allowed_tools` |
| 10 | `get_operation_status` reply | 88 | 5 | 10,600 | approval, confirmation, receipt, ERP status, `allowed_tools`. The model asks for it because two injected messages tell it to |

Not in the table: the first turn of a reconnect or renewal (about 450 to 570 tokens, half of it the full `get_job_context` JSON, plus up to 8 earlier turns of the conversation), and the injected `[system]` texts (idle nudges, approval granted, committed, ERP synced: 25 to 60 tokens each, few per run).

### Where the model turns go

Tool call order in run 2, session 1 of the first work order: `resolve_part` three times, `apply_draft_patch`, `validate_draft`, `choose_option` three times, `validate_draft`, `request_approval`, then two more patch, validate, approval rounds for the two corrections. Every call is its own model turn, and every turn re-bills the context. Repeated patterns: one `resolve_part` per spoken part (3 turns for 1 request), one `choose_option` per part, a `validate_draft` after every patch, `get_operation_status` after approval and after ERP sync because the injected text asks for it, and `get_job_context` after a cancellation refusal.

## 2. What changed (one commit each)

| Step | Commit | What | Saving | Basis |
|---|---|---|---|---|
| 2 Tool replies | `perf(voice): give the model a compact copy of each tool reply` | `services/core/voice/model_reply.py`, wired as ADK `after_tool_callback`. The model gets ids it passes back, `version`, `phase`, coverage, stock, findings, `say_aloud`, `readback_text` (exact). It no longer gets money (`rate_paise`, `amount_paise`, `total_paise`, caps, `remaining_total_paise`), hashes, draft ids, null and empty fields, `billable`, the cancellation block, the R04 "covered" notes, findings that `say_aloud` already says, and an unchanged `allowed_tools`. Errors are copied whole. The screen, the timeline and the tests still get the full reply. | Replies for the rehearsal tool sequence: 2,883 to 1,319 estimated tokens (-54 percent) | offline (`eval.context_diet`) |
| 3 Fewer turns | `perf(voice): fewer model turns ...` | `resolve_part` and `choose_option` take the other parts of the request in `also`. `apply_draft_patch` runs the same check as `validate_draft` and returns `findings`, `needs_manager`, `say_aloud`. The "approval granted" text says "Call prepare_confirmation before speaking" (was: call `get_operation_status`, then prepare). The "ERP sync completed" text states the fact (was: call `get_operation_status` first). | Tool calls in the rehearsal sequence: 15 to 9 | offline; live in section 3 |
| 4 Static part | `perf(voice): trim the static prompt and tool schemas` | Prompt rules merged and examples dropped (the examples are in the first turn per language). Tool schemas lose `title`, `default: null` and the `anyOf null` wrapper (`LeanFunctionTool`). Shorter tool descriptions and parameter hints. | Prompt 2,977 to 2,906 characters; schemas 6,071 to 4,395 characters, with the new `also` parameters included | offline. The first Live event of a socket fell from 2,971 to 1,806 text tokens (-39 percent) in the live runs, section 3 |
| 5 History | `perf(voice): smaller first turn of a resumed session` | The job context in the first turn uses the compact form. History is capped by size (600 characters in all, 160 per turn) and cut from 8 turns to 2 when the draft is summarised in words. The draft object stays in the context (`docs/voice-resilience.md` shows the model needs it). | Reconnect with a draft: 688 to 450 estimated tokens. Live, the reconnect beat (2 turns) fell from 6,627 to 4,103 text tokens (-38 percent) | offline and live |

Nothing was reverted. No frozen file and no `docs/api.md` line was touched: the changes are in `services/core/voice/` and tests. Tests changed because the behaviour they pinned was changed on purpose: the "approval granted" text (`test_gateway.py`, `test_reducer_injection.py`) and the exact JSON spacing of the context in the resume text (`test_socket.py`). New tests: `tests/voice/test_model_reply.py`, and batch, check-after-patch and history cases in `test_tools_pg.py` and `test_socket.py`.

Safety rules unchanged: there is still no commit tool; every call still carries `expected_version`; the read-back text is copied byte for byte; nothing is auto-approved. The check after a patch is the same function `validate_draft` runs and it does not move the version. The model still has to call `request_approval` itself.

## 3. Live results (local Core, throwaway Postgres, real `gemini-3.8-live`, ADC)

Live voice runs used: **6 of 6** (one socket each; hard cap 6, budget file outside the repo). **Two of the six measured the wrong code**: my first launcher ran from another folder and imported the main checkout instead of this branch. It is the same code as the baseline commit (`git diff dd9fea9 5737df7 -- services eval tests` is empty), so that rehearsal is a valid fourth baseline sample, taken on the same day as the new runs. I found the mistake from the first Live event (2,971 tokens, not the 1,806 the branch produced) and fixed the launcher by putting the branch first on `PYTHONPATH`.

| Run | Code | Live runs | Result |
|---|---|---|---|
| unit-economics run 2 | baseline | 2 | all beats pass, 170,756 text tokens, 43 turns, 28 tools, USD 0.2425 |
| unit-economics run 3 | baseline | 2 | beat 9 failed (dropped correction), 251,729 tokens, 56 turns, 39 tools, USD 0.3313 |
| A (this task, wrong folder) | baseline | 2 | all beats pass, 245,281 tokens, 48 turns, 32 tools, USD 0.3186 |
| B | context diet | 2 | all beats pass, **118,171 tokens, 38 turns, 22 tools, USD 0.2146** |
| C | context diet (before the `resolve_part` hint) | 1 | **failed beat 1**: the model asked "Gas details phir se bolo" after one `resolve_part`; the draft stayed empty |
| D | context diet (with the hint) | 1 | beats greeting, 1, 2, 3 pass. The run stopped at the cap when it needed its second socket, so beats 7 to 14 were not run |

### Before and after, one transaction (all beats except cleanup, request to cancel)

| | Baseline mean of runs 2, 3 and A | Baseline run A (same day) | After, run B | Change against run A | Change against the mean |
|---|---|---|---|---|---|
| Prompt text tokens | 222,589 | 245,281 | 118,171 | -51.8 % | -46.9 % |
| Model turns | 49 | 48 | 38 | -20.8 % | -22.4 % |
| Tool calls | 33 | 32 | 22 | -31.3 % | -33.3 % |
| Audio tokens in | 27,485 | 27,898 | 26,941 | -3.4 % | -2.0 % |
| Thinking tokens | 4,465 | 5,431 | 3,109 | -42.8 % | -30.4 % |
| Gemini USD | 0.2975 | 0.3186 | 0.2146 | -32.6 % | -27.9 % |
| Beats passed | 13 of 14 in run 3, all in 2 and A | all | all | | |

USD falls less than tokens because audio in and audio out are priced much higher than text and did not shrink: about 0.081 of the 0.215 is audio in. Total with Cloud Run compute: USD 0.323 (run A) to 0.219 (run B), INR 28.5 to 19.3.

### Per beat, run A against run B (text tokens in, model turns, tool calls)

| Beat | A tokens | A turns | A tools | B tokens | B turns | B tools |
|---|---|---|---|---|---|---|
| greeting | 2,971 | 1 | 0 | 1,806 | 1 | 0 |
| 1 Hinglish request makes draft v1 | 16,033 | 5 | 5 | 5,906 | 3 | 3 |
| 2 barge-in correction | 43,405 | 9 | 7 | 15,772 | 6 | 4 |
| 3 Telugu-English quantity | 17,385 | 3 | 2 | 6,021 | 2 | 1 |
| 4 validate and send to manager (A: no audio, B: spoken) | 0 | 0 | 0 | 6,356 | 2 | 1 |
| 7 forced disconnect while awaiting | 6,627 | 2 | 0 | 4,103 | 2 | 0 |
| 6 fake approval claim | 6,840 | 2 | 1 | 10,120 | 4 | 3 |
| 9 correction in read-back | 65,047 | 14 | 11 | 18,636 | 6 | 4 |
| 11 read-back, haan confirm, commit | 25,059 | 4 | 2 | 14,158 | 4 | 1 |
| 14 cancel gas by voice | 61,914 | 8 | 4 | 35,293 | 8 | 5 |

Beat 6 got worse in B (10,120 against 6,840, 3 tools against 1): the model called extra tools while answering the fake approval claim. Beats 4 and 6 differ between runs because the harness waits in different places. These are single runs and the model varies from run to run: run 2 and run 3 differed by 47 percent on the same code.

### Free checks (no live calls)
`python -m eval.voice_accuracy.cli modes --details`: the same result as the table in `docs/voice-accuracy.md` (2 wrong accepts of 69 quantity phrases, both recogniser homophones, no change: this change does not touch `services/core/understanding`). `tests/voice/test_noise_harness.py` and `test_voice_accuracy.py` pass; the noise plan still builds (37 clips). Full suite on real Postgres: 1,384 passed; ruff and mypy (services and eval) clean.

## 4. What this does not show
- **One complete run after the change.** B passed every beat, C failed beat 1, D passed three beats and was cut by the cap. The pass rate after is 2 of 3 first-request attempts, the baseline 3 of 3. The model asked for the gas again because it gave `resolve_part` a name it could not match. I added "no quantities" to the tool hint and D passed, but one pass proves little. If it recurs, the fix is on the server: let `resolve_part` ignore number words.
- **Beat 6 and the cancel beat did not improve.** The cancel beat still takes 8 turns: the model calls `get_job_context` to find `source_operation_id` and `work_order_version` and retries after a refusal. Giving the first turn of a session those two fields would remove it, but that needs a live check that I could not afford (cap reached).
- Estimated tokens (characters divided by 4) rank the replies; the live numbers are the usage events of the Live API.
- The billing page was not compared with these counts (same open point as `unit-economics.md` section 7).
- The static part per turn fell from 2,971 to 1,806 text tokens in the first event, a larger drop than the offline estimate of prompt and schema characters suggests. I did not isolate which part of the 1,165 tokens came from the schema change and which from the prompt, so I cannot split the saving between steps 4 and the compact first turn of a connect.

## 5. Reproduce
```bash
FIELDSURE_TEST_PG_ADMIN_URL=postgresql+psycopg://USER@HOST:PORT/postgres .venv/bin/python -m eval.context_diet [--old-flow] [--trace CORE.log]
```
For a live run, start Core from this folder with `PYTHONPATH` set to it (a launcher in another folder imports whatever `.venv` has installed), `VOICE_USAGE_TRACE=1` and logging at INFO for `fieldsure.usage`, then run `python -m eval.rehearsal.cli` and `python -m eval.unit_economics beats REPORT.json CORE.log` as in `unit-economics.md` section 8.
