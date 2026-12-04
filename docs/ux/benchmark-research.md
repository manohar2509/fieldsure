# UI benchmark: research and teardown

Date read: 5 Dec 2026. Author: the `ui-benchmark` session. Scope: documents only. This is Part 1 (research) and Part 2 (teardown) of the benchmark. Gaps are in `benchmark-gaps.md`, the design language and task list are in `design-language.md`, and mockups are in `mockups/`.

## How to read the evidence

Every claim has one of three marks.

| Mark | Meaning |
|---|---|
| **Read** | I opened the page on 5 Dec 2026 (through a fetch agent) and the fact is on the page. |
| **Search** | The fact comes from a search result summary only. I did not open the page. Treat as likely, not proven. |
| **Not verified** | I tried and could not confirm it. We do not build on it. |

No screenshot of any outside product is copied or invented. Where a product's look matters, I describe the pattern from its documentation and say so. Hosted dashboards that sit behind a login (Vapi, Retell, ElevenLabs) were not seen; only their public docs were read.

## Part 1: what each product does

### Voice and agent platforms

| Product | What the page says | Mark | URL |
|---|---|---|---|
| Vapi, call detail | A call has a detail page with tabs: Transcripts, Logs, Analysis, Structured Outputs, Messages, Call Cost, Latency Summary. A waveform player sits on top when a recording exists. Transcript is speaker-labelled bubbles with a time and offset, and tool calls can appear inline. Logs have time, level, category (Tool, Model, Voice, Endpointing, Latency, Webhook). Latency Summary shows turn count, average turn latency, a per-stage split (transcriber, endpointing, LLM, voice, transport) and a per-turn table in milliseconds. Analysis has Summary, Success Evaluation and extracted Data. Cost is split by STT, LLM, TTS, platform. | Read | https://docs.vapi.ai/observability/logs/call-logs |
| Vapi, logs overview | Logs section has five tabs: Calls, Chat, Sessions, Webhooks, API, with time-range filters. Support threads say turns where the assistant calls a tool report zero model latency. | Read (overview), Search (support thread) | https://docs.vapi.ai/observability/logs/overview |
| Retell AI, QA | Three levels: Call QA Overview (metric grid, trend charts, top questions table), Detailed Calls (sortable table, one row per call, with evaluation result, latency P50, tool call accuracy, word error rate), and a Call QA Sheet per call: overall pass or fail with a score, passed metrics with a green check, failed metrics with a warning icon, notes, and a transcript with transcription errors and corrections shown inline. A reviewer can override a metric for one call (calibration). Individual tool calls are shown only as an accuracy metric. | Read | https://docs.retellai.com/ai-qa/view-qa-results |
| Retell AI, latency | Per-call latency is on the Call History page. The API returns end-to-end, LLM, TTS, ASR and network latency with p50, p90, p95, p99, min and max. | Read | https://docs.retellai.com/reliability/check-actual-latency |
| ElevenLabs Agents, analytics | Analytics tab with a General view (call count, duration, cost, volume over time), a Workflow graph view (entries, time spent, terminations per node, "See conversations" jumps to history), and Tools and LLMs tabs (tool error rate and latency, time to first sentence). Filters by agent, language, source, model, tool type, error type. Turn-taking latency shown as p50, p90, p99. Live active calls are a metric. Per-conversation view was not described on the pages I read. | Read | https://elevenlabs.io/docs/conversational-ai/dashboard |
| LiveKit Agents, agent state | The agent publishes one of: connecting, pre-connect-buffering, initializing, idle, listening, thinking, speaking, disconnected, failed. The docs tell UI authors to use boolean getters (can listen, is connected, is pending, is finished) instead of raw states, and to show "failed" with its reasons. Custom state such as the current tool is meant to be sent separately. Audio visualisers take the volume level and the state as inputs. | Read (states), Search (visualisers) | https://docs.livekit.io/frontends/build/agent-state/ |
| Hume EVI | Transcripts carry expression measures. A search result says EVI and TTS APIs were scheduled to end on 13 Nov 2026. We do not copy anything from Hume. | Search | https://dev.hume.ai/docs/speech-to-speech-evi/overview |
| Bland AI, Cartesia, Deepgram Voice Agent console, Notion AI | I did not find a page I could verify that describes their UI. Not used. | Not verified | none |
| YC voice companies | The YC directory lists voice and call companies in 2026 batches (for example Samora AI W2026, AgentPhone P2026, Callab AI P2026, and earlier Roark W2025, which tests and monitors voice agents). I read the directory search result, not their product UIs. No UI claims are made about them. | Search | https://www.ycombinator.com/companies/industry/conversational-ai |

### Agent and AI work tools

| Product | What the page says | Mark | URL |
|---|---|---|---|
| Granola | While capturing, animated green bars sit at the bottom of the note. A waveform button opens a transcript panel. Bubbles are colour coded: grey on the left for system audio ("Them"), green on the right for the microphone ("Me"). The panel has stop and resume, search, copy per chunk. A small floating live indicator appears when another app is in front. AI-written notes are grey and the user's own are black. Notes link to the transcript for checking. Audio is never saved. | Read (transcription page), Search (grey vs black, links to transcript) | https://docs.granola.ai/help-center/taking-notes/transcription |
| Linear | Command menu groups commands by function and orders the groups by the current view, with icons to help skimming (Dec 2019 post). The Mar 2026 refresh made the sidebar dimmer so content wins, reduced icon use, and made borders lower contrast. Keyboard-first and optimistic updates are described by third parties. | Read (2019 post, 2026 post), Search (keyboard-first, optimistic) | https://linear.app/changelog/2019-12-18-new-command-menu and https://linear.app/blog/behind-the-latest-design-refresh |
| Cursor | A floating review bar accepts or rejects changes file by file. A checkpoint is saved before the agent edits so a user can go back. Forum threads show users complaining when per-change accept buttons went missing: review controls are what users defend most. | Search | https://docs.cursor.com/agent/review |
| Perplexity | LangChain's write-up says users waited longer when the product showed the plan step by step with expandable steps. Sources show before and beside the streamed answer, with numbered references. Exact production labels were not confirmed. | Search | https://langchain.com/breakoutagents/perplexity |

### Approval and spend products

| Product | What the page says | Mark | URL |
|---|---|---|---|
| Ramp | Approvers approve or reject from a mobile Home. The approval chain and progress are visible on mobile. Approver steps can require all, any, or multiple. A separation-of-duties toggle removes the requester from the chain. Routing is fixed when the request is created. A Spend Request Agent shows "Approval recommended", "Review recommended" or "Rejection recommended" with its reasoning, visible to admins, advisory only. Receipt capture shows one of three states after a photo: matched, drafted, or no match yet, with a retry action on failure. | Read | https://support.ramp.com/hc/en-us/articles/20843280013459-Setting-up-spend-request-approvals and https://support.ramp.com/ramp-mobile-app |
| Brex | A flagged expense shows a flag icon in the table, and inside the item a banner explains why. Flags come from rules, a model and the admin's policy builder. The page says a flag means "look closer", not "denied". The mobile app opens on a task inbox of approvals and items missing information. | Read | https://www.brex.com/support/flagged-expenses and https://www.brex.com/product-announcements/view-tasks-at-a-glance-in-the-brex-mobile-app |
| Expensify | Search results did not describe its approval UI. | Not verified | none |

### Field service and maintenance

| Product | What the page says | Mark | URL |
|---|---|---|---|
| ServiceTitan Field Mobile App | A technician presents an estimate, collects a signature, converts it to a sale, adds invoice items, takes payment. The app syncs with the office so job data is current. Invoice items can be viewed offline but not totalled. | Search | https://help.servicetitan.com/mobile/docs/servicetitan-mobile-cheat-sheet |
| Limble (Feb 2026 rebuild) | A "technician-first" mobile app with calendar and completed task views, offline work, fast global search and QR scan for assets and parts. It is now the default for new customers. | Search | https://www.manufacturingdive.com/press-release/20260226-limble-launches-technician-first-mobile-app-for-speed-reliability-and-mai/ |
| UpKeep | The mobile app opens on a Work Orders dashboard. A redesign in April 2025 gave a cleaner work order layout. Time and cost are tracked from the moment a work order or a part is opened. | Search | https://upkeep.com/product-releases/upkeep-product-release-april-3-2025/ |
| Samsara Driver | Four countdown dials (break, drive, shift, cycle), the most limiting one is highlighted. A pop-up warns when a limit is near. Home screen modules depend on the driver's role. Logging is tap a status, then save; certify is a separate step. | Search | https://kb.samsara.com/hc/en-us/articles/360043178192-HOS-Dials-in-the-Driver-App |
| Zebra and Vocollect voice picking | The worker reads back a short check digit posted at the location, and a mismatch raises an alert at once. This is a spoken confirmation of a small code. | Search | https://www.zebra.com/gb/en/resource-library/faq/what-is-voice-picking.html |
| Jobber, Housecall Pro, Fieldwire, Zuper, Hey Marvin | I did not read a page for these. Not used. | Not verified | none |

### Design systems and standards

| Source | What it says | Mark | URL |
|---|---|---|---|
| Radix AlertDialog | Focus is trapped, Escape closes and returns focus to the trigger. Parts: Overlay, Content, Title, Description, Cancel, Action. `data-state` is `open` or `closed` on trigger, overlay and content, which is what enter and exit animation hooks on. Cancel and Action should look different. | Read | https://www.radix-ui.com/primitives/docs/components/alert-dialog |
| Radix Toast | Default 5 s, pauses on hover, focus and window blur. Swipe to dismiss with exposed CSS variables. `foreground` toasts are announced at once, `background` toasts wait. The docs say not to keep a toast open to wait for a user answer; use an alert dialog. | Read | https://www.radix-ui.com/primitives/docs/components/toast |
| shadcn/ui | Sheet extends Dialog. Drawer now uses Base UI instead of Vaul and has swipe direction and snap point attributes. Toast also moved to Base UI. | Read | https://ui.shadcn.com/docs/components/drawer |
| WCAG 2.2 target size minimum (2.5.8, AA) | At least 24 by 24 CSS pixels, with exceptions for spacing, equivalent controls, inline links, user agent controls and essential size. | Read | https://www.w3.org/WAI/WCAG22/Understanding/target-size-minimum |
| WCAG 2.2 target size enhanced (2.5.5, AAA) | At least 44 by 44 CSS pixels. The page recommends larger targets for controls used often, controls whose result is hard to undo, and steps in a sequence. | Read | https://www.w3.org/WAI/WCAG22/Understanding/target-size-enhanced |
| WCAG 2.2 animation from interactions (2.3.3, AAA) | Motion triggered by interaction must be switchable off unless essential. Colour and opacity changes are outside the definition of motion. `prefers-reduced-motion` is a listed technique. | Read | https://www.w3.org/WAI/WCAG22/Understanding/animation-from-interactions |
| Apple Live Activities (HIG) | The page body did not load in my fetch. A search summary lists compact, minimal and expanded presentations plus a Lock Screen one, but it also said these have no interactive buttons, which I believe is out of date. I do not use this page for any rule. | Not verified | https://developer.apple.com/design/human-interface-guidelines/live-activities |
| Material 3 motion tokens | The fetch returned only a title. Search results disagree on curve values. I do not quote M3 numbers. Our durations are our own decision (design-language section on motion). | Not verified | https://m3.material.io/styles/motion/easing-and-duration/tokens-specs |
| Apple and Google voice UI guidance | Not read. | Not verified | none |

## Part 2: teardown of 15 patterns

Fit column uses three people: **T** the technician (oily hands, noisy plant, one thumb), **M** a manager approving on a phone, **O** an Ops lead watching a board. Y means it fits as is, A means adapt, N means skip.

| # | Product and pattern | Why it works for the user | How it is built | T | M | O |
|---|---|---|---|---|---|---|
| 1 | LiveKit: one named agent state (listening, thinking, speaking, failed) drives the whole screen, with booleans for UI code | One source of truth, so the mic strip, the button and the sound never disagree. Failure has its own state with reasons. | A state attribute on the participant, read by hooks such as `useAgent`. A visualiser takes volume plus state. | Y | A | Y |
| 2 | Vapi: call detail as tabs with a transcript where tool calls appear inline, plus a per-stage latency table | A reviewer can answer "what did it do and how slow was it" in one place. | Tabbed page. Transcript bubbles with time offsets. Latency table per turn. | N | N | Y |
| 3 | Retell: per-call QA sheet with a score, green checks for passed metrics, warning icons for failed ones, and a reviewer override | The outcome is explained, not just scored. The override gives a human the last word. | Table to detail sheet. Metric rows with icon plus text. | N | A | Y |
| 4 | ElevenLabs: fleet analytics with filters and percentile latency, plus a live active calls count | An Ops lead sees health in one glance and drills down by filter. | Dashboard tabs, time series, group-by filters. | N | N | Y |
| 5 | Granola: a quiet "capturing" bar, a transcript panel you open on demand, mic and system audio colour coded and aligned left and right | Shows that something is listening without taking the screen. The transcript is there when you doubt. | Bottom bar with animated bars, side panel, two bubble colours. A floating indicator when the app is not in front. | A | N | A |
| 6 | Granola: AI text in grey, own text in black, with links back to the transcript | Shows which words are machine words and lets you check them. | Colour role per author, link from summary to source. | A | Y | Y |
| 7 | Linear: dim chrome, bright content, low-contrast borders, command menu ordered by current view | Calm screens where the one thing that matters is the strongest. | Design tokens for surface levels, a menu that ranks by context. | A | A | Y |
| 8 | Cursor: review bar with accept or reject per change, and an automatic checkpoint before the agent acts | The human approves small pieces and can always go back. | Floating bar, per-file navigation, snapshot before edits. | N | A | A |
| 9 | Perplexity: the plan appears as steps, sources appear before the answer, steps expand | Waiting feels shorter and the user can see the work. | Streamed step list with expanders. | A | N | A |
| 10 | Ramp: approval chain visible on mobile, advisory recommendation with reasoning, separation of duties toggle | The approver sees who else decides and why the system leans one way, but still decides. | Visual workflow builder, status per step, an agent that only recommends. | N | Y | Y |
| 11 | Brex: a flag icon on the row and a banner inside that explains the flag, worded as "look closer" | Risk is explained in one plain sentence and is not a verdict. | Rule, model and policy flags feeding one banner component. | N | Y | Y |
| 12 | Brex and Ramp: the phone opens on a task inbox, not a menu | The manager's first screen is the work. | Inbox list with counts, tap to a detail view. | N | Y | A |
| 13 | Zebra and Vocollect: read back a short check digit to confirm | Confirmation is short, spoken, and hard to do by accident. Matches our "haan confirm" plus a visible phrase. | Voice dialogue with an alert on mismatch. | Y | N | N |
| 14 | Samsara: a few countdown dials with the most limiting one first, and a pop-up as a limit nears | A driver does not read; they glance. The tightest limit is always the one shown. | Dial components, role-based home modules. | Y | A | N |
| 15 | Radix and shadcn: alert dialog and sheet with focus trap, escape to cancel, state attributes for animation, toasts that pause on hover and focus | Correct keyboard and screen reader behaviour for free, and one hook (`data-state`) for enter and exit motion. | Headless primitives plus our tokens. Radix Toast is not meant to wait for a user answer. | A | Y | Y |

### What the teardown says in four lines

1. The best voice products show state as a small set of named states and spend their design effort on the review screen afterwards (Vapi, Retell, ElevenLabs). We have no review screen for a call.
2. The best approval products show why, who else, and what the system suggests, in plain words (Ramp, Brex). We have why, but not the chain or a suggestion.
3. The best agent tools show the work as it happens and give a way back (Perplexity, Cursor). We show nothing between "listening" and the basket.
4. Field apps for gloved use stay glanceable: a few big elements, one role per home (Samsara, Limble). Ours is close here and should stay simple.

### Things we should not copy

- Emotion or expression scoring (Hume): no business reason, and the product line is being retired.
- Floating overlays and auto-dismissing toasts for anything that needs a decision (Radix says so itself).
- Aggregate-only dashboards with no way to open one call (ElevenLabs pages I read).
- A dark, dense developer console for the technician or manager. It is the right look for Ops only.

## Honest limits

- No hosted dashboard was opened. All claims about Vapi, Retell and ElevenLabs come from public documentation.
- Apple Live Activities and Material 3 numbers are not verified; they carry no rule in our spec.
- Search-marked rows are good leads and should be re-read before anyone quotes them outside this repo.
