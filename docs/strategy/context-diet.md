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
