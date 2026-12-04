# Problem statement and benchmark

This is the hackathon problem statement we are judged against (Build with Google Gemini, Track 2), kept here so every agent builds to it. Section 1 is the statement as given. Section 2 is our scorecard against it. Update section 2 whenever a result changes, and never mark a row "done" without evidence in `docs/`.

## 1. The statement

**Problem.** Many business operations still depend on manual, multi-step processes: updating a ledger, logging a field visit, booking a service, filing a claim, recording a delivery, capturing a compliance check. In India, a large share of these instructions and updates arrive as spoken input in regional languages or mixed-language speech, often on a phone, in noisy and imperfect conditions.

A single spoken request may need to be understood, validated, checked against business rules, matched with other data, written into one or more systems, approved by a person and confirmed back to the user. Done manually, this is slow, inconsistent and error-prone. As volumes grow and contributions span many languages, it becomes difficult to scale.

The opportunity goes beyond transcribing speech. A voice-first agentic workflow can take a spoken instruction in the language people actually speak and carry it through to a completed business transaction, with a human involved only where judgment or approval is needed.

**What participants build.** A real-time, voice-driven agentic workflow using native audio-to-audio capabilities of Gemini (such as the Gemini Live API on Google Cloud) that converts spoken instructions into completed business actions across connected APIs, ledgers, databases or inventory systems.

The agent must be action-oriented, not a passive chatbot. It should handle natural spoken dialogue, including mid-sentence interruptions and corrections, regional accents and code-switched speech such as Hinglish or Tanglish. It should decide the right next step, coordinate multiple actions in one workflow, handle exceptions, and involve a human when approval or judgment is required. It should then confirm the outcome back to the user by voice.

**What we decide, and must define in the submission:**
1. Target user and setting: who uses it, in what physical environment.
2. Operational friction: the exact manual process or bottleneck automated.
3. Action execution path: how spoken intent reaches a database or API action, and how the result is confirmed to the user.
4. Commercial viability: measurable, scalable ROI and unit economics at scale.

**Key capabilities asked for:**
- Native real-time voice: voice as primary input, sub-second responses, natural turn-taking, smooth interruptions and spoken corrections.
- Vernacular and code-switched fluency: Indic languages, dialects, mixed-language speech, regional names and local terms.
- Tool and API calling to ledgers, inventory, CRMs, booking or ticketing tools.
- Multi-step orchestration in one workflow.
- Intelligent decision-making: the right next step from the spoken input and its context.
- Exception handling: incomplete, ambiguous, duplicate, out-of-policy or unusual requests, including low-confidence understanding caused by noise or unclear speech.
- Human in the loop where approval, authorisation or judgment is needed.
- Transaction safety: confirm important actions (for example a spoken read-back) before executing, with the ability to undo or correct.
- Workflow visibility: show the actions the agent took and where a human stepped in.
- Acoustic and field resilience: reliable under real-world noise.

**The demonstration must include:**
- A live voice interaction with natural turn-taking and at least one interruption or spoken correction.
- Spoken input in more than one language, or code-switched, ideally with realistic background noise.
- A multi-step workflow that executes at least one real backend action (a mocked system is acceptable).
- How an exception or uncertain input is handled, including where a human is required.
- Visible response latency and a view of the actions the agent took.

Submissions should show measurable value: transactions completed, level of automation, time or effort saved, errors avoided, language coverage, and cost per transaction or ROI at scale.

**Optional bonus.** Show how spoken contributions can be classified, summarised or transformed into content for different audiences, languages or channels.

## 2. Our scorecard (5 Dec 2026)

Status: **Met** has evidence in `docs/`. **Partly** is built, with a stated gap. **Open** is not proven or not built. Evidence points to the document that holds the numbers.

### The four things we must define
| Item | Where we answer it | Status |
|---|---|---|
| Target user and setting | Commercial HVAC AMC technician on a plant-room or rooftop site, hands busy, noisy, on a phone. `docs/strategy/usp-and-pitch.md` | Met (as text) |
| Operational friction | Repair request, contract coverage, repeat-repair check, stock, spending caps and manager approval done by phone calls and paper. `docs/strategy/flows-and-pain-points.md` | Met (as text) |
| Action execution path | Spoken request, server rules R01 to R11, draft, manager approval, server read-back, "haan confirm", one Postgres transaction, outbox to ERP, spoken receipt. `docs/architecture.md`, `docs/spec-v4.2.md` | Met |
| Commercial viability | Cost per transaction and ROI. `docs/strategy/unit-economics.md` | **Partly**: cost per transaction measured on 3 local runs (USD 0.05 to 0.40, central 0.18) with sourced prices. Time saved rests on an assumed manual baseline. ROI table is assumption driven. No bill check yet |

### Key capabilities
| Capability | Status | Evidence and gap |
|---|---|---|
| Sub-second responses | **Open** | Median 1.8 s end of speech to first agent audio (n 17, p90 2.5 s). Target 1 s not met. `docs/runbook.md` demo rehearsal |
| Interruption and spoken correction | Met | Barge-in 0.07 s on staging. A correction after approval voids it (staging run S2). Three-clean-runs check on the current build is still to run |
| Hinglish and Telugu-English | Partly | Rehearsal used synthetic voices, not real speakers. Native Telugu wording review open. Tanglish and Tamil not claimed. `docs/ux/language-support.md` |
| Tool and API calling | Met | Eleven tools, no commit tool. `tests/voice/test_tools_schema.py` |
| Real backend action | Partly | Postgres commit proven. Live ERPNext v16 outbox proof passed. ERP delivery on staging needs the Scheduler sweep deployed |
| Multi-step orchestration | Met | Validate, approval, read-back, commit, cancel, completion, credit note |
| Intelligent next step | Met | Server gate and rules decide the allowed tools each turn |
| Exception handling: duplicate, out-of-policy, stale | Met | Ablation and stress buttons. `docs/ablation-results.md`. The technician screen now says "not sure I heard that" (heard text, number in bold), "needs your manager" with the wait, and a plain banner for stale, duplicate and stock refusals, in en, hi-en and te-en |
| Exception handling: low confidence from noise | **Partly** | Quantity and magnitude checks are fail-open. No noise measurement yet. `docs/voice-accuracy.md` |
| Human in the loop | Met | Manager approval bound to draft id, version and hash |
| Transaction safety, undo | Met | Server read-back, fresh confirm in 30 s, voice cancel with compensation (M3) |
| Workflow visibility | **Partly** | Ops trace and manager card exist. The action timeline (heard, tool call, server decision, human step, confirmation, save, ERP) is built on branch `claude/action-view-866f07` and tested on Postgres, but needs change request 25 approved before it is on main. Not yet seen on a live session |
| Acoustic and field resilience | **Open** | No plant-room or speaker noise numbers. A noise harness is being built |

### Demonstration requirements
| Requirement | Status | Note |
|---|---|---|
| Live voice, interruption or correction | Partly | Works in rehearsal. Three clean runs on the current build still to do |
| More than one language or code-switching, with noise | Partly | Languages yes. Noise not shown |
| Real backend action | Met | Postgres. ERP on staging pending deploy |
| Exception and human involvement | Met | Manager approval, blocked stress cases |
| Visible latency and action view | **Partly** | Latency: the gateway measures end of speech to first agent audio, the technician sees a badge, Ops sees last, median and slowest tenth (built and unit tested; no live measurement of this build yet, the rehearsal median of 1.8 s is from the harness). Action view: see Workflow visibility, pending change request 25 |

### Measurable value to show
| Metric | Status |
|---|---|
| Transactions completed | Rehearsal counts only. No volume data |
| Level of automation | Not measured |
| Time or effort saved | Partly: FieldSure side measured (45 to 193 s, synthetic voices), manual side assumed (10 to 24 min). Saving modelled at 6.5 to 23 min. `docs/strategy/unit-economics.md` |
| Errors avoided | Partly: ablation counts unsafe attempts blocked, in our harness (0 of 650 let through, against 50 of 50 and 300 of 300 for a direct tool). Not field rates |
| Language coverage | Hindi, Telugu, English. Tamil left out |
| Cost per transaction, ROI at scale | **Partly**: USD 0.05 to 0.40 per transaction, fixed staging about USD 11 a month, break-even at about 5 to 11 minutes saved per transaction. Prices read 5 Dec 2026. Needs a check against Cloud Billing. `docs/strategy/unit-economics.md` |

### Bonus
Classify or summarise spoken contributions into content for other audiences or channels: **Open**, not built. Cheap candidate: a manager summary of a day's spoken jobs in the manager's language.

The detailed audit of the exception, latency and action-view requirements, with the build plan, is in [output-requirements-audit.md](output-requirements-audit.md).

## 3. What this means for the next work
In order of how much each gap costs us with the judges:
1. Check the cost figures against Cloud Billing and time a real manual baseline (the model is built; see `docs/strategy/unit-economics.md`).
2. Visible latency and an action view on screen, and a latency number we can defend.
3. Noise and field resilience numbers (in progress).
4. Three clean demo runs on the current build.
5. ERP delivery on staging.
6. Dashboards that show the workflow (in progress).
