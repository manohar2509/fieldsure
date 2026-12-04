# Technician UI research: shell, information, settings, and what to build

Written 5 Dec 2026 against `main` at `8e5c899`. Documents only. No code, API or schema was changed. Mockups: [shared-shell.html](mockups/shared-shell.html) and [technician-job-states.html](mockups/technician-job-states.html) (open them in a browser, they need no server).

This builds on `design-system.md`, `ui-retrospective.md`, `technician-ux-review.md`, `technician-consistency-plan.md` and `language-support.md`. It does not repeat their findings. Where it disagrees with them it says so (section 9).

## 0. How this was done, and what it cannot show

- Ran Core (own throwaway database `tech_ui_research` on the compose Postgres, demo seed, `DEMO_LOGIN_ENABLED=true`), the fake voice server and Vite. Signed in as Ravi (technician), Priya (manager) and Ops Desk with the demo login. Looked at the technician home, job screen, first run, profile menu and settings sheet at 375x812, and at 1280x800. Measured header and card heights with the browser console.
- Traced every setting by reading code: `prefs.ts`, `MenuSheet.tsx`, `Tech.tsx`, `useVoice.ts`, `voiceSession.ts`, `audioEngine.ts`, `capture.worklet.ts`, `protocol.ts`, `services/core/voice/*`, `workflows/auth.py`, `workflows/confirmation.py`, `db/repo/auth.py`.
- The built-in browser blocks the microphone, so I saw the real "Microphone blocked" state but not live listening, hearing or speaking, a read-back, or the manager wait screen. For those I read the code and the existing tests. I did not hear any audio, so nothing here is a claim about how the agent sounds.
- Product examples come from web searches on 5 Dec 2026. Where a source is a vendor page, a patent or a forum post, the text says so. Where I found no precedent, the text says that too.
- I did not test on a real phone, with gloves, in sun or in noise. Every number about noise below is a proposal to be measured, not a result.

## 1. Findings, ranked

| # | Finding | Evidence | Why it matters |
|---|---|---|---|
| F1 | **The job screen tells the technician nothing about the job before they speak.** The server already sends the contract id, covered or not per part, stock per van and depot, and both spending caps (`GET /v1/jobs/WO-4412`). The screen shows "Speak", an example phrase and "Nothing written yet". `useJobContext` is fetched, then used only inside the read-back and the details sheet. | `Tech.tsx` `JobScreen`; screenshot at 375: header, mic card, one white box, one big green button, the rest empty grey. | This is the real reason it feels dull. It is empty, not badly styled. A technician cannot see "gas is not covered, the van has 5 kg" without asking the agent. |
| F2 | **Three headers, two components.** Manager and Ops share `.shell-header` (52 px, brand glyph, nav tab, avatar and name). The technician has `.tech-account-header` (69 px, plain text "FieldSure", no glyph, no nav, name hidden at 375) and under it a second bar `.tech-header` (50 px, back and title). Together 119 px, 15% of an 812 px screen. | Measured in the pane. `App.tsx` renders the shell only when `role !== "technician"`. | Looks like two apps. The technician loses 63 px that could hold content. The consistency plan asked for "one header" and got two stacked ones. |
| F3 | **"Noisy place" does nothing.** It is stored in `localStorage` and read by no code. The label promises "headset recommended". No speaker or earpiece option exists. | `grep noisyPlace`: only `prefs.ts` and `MenuSheet.tsx`. `hello` carries only `mode` (`protocol.ts`). | A setting that looks like it helps and does not is worse than none: the technician trusts it in the plant room. |
| F4 | **The voice indicator is half real.** "Hearing" comes from the phone's own loudness (step 3 of 8), not from the server's speech detection. The agent's own state (working, waiting on a tool) is never sent to the browser. There is no confidence value anywhere: the adapter reads only `text` and `finished` from the transcription. | `MicLevel.tsx` `HEARING_STEP`; `adk_adapter.translate`; `ServerMessage` has 7 types, none for agent state. | The owner's question "what is the agent doing right now" cannot be answered honestly today. A fake spinner would be worse than a gap. |
| F5 | **Mic failure is a dead end with instructions.** Blocked mic shows red text and START again. No typed or tap alternative, no "your draft is safe". | Seen in the pane. `T-13` (tap choices and typed answers) is Release 2 and frozen. | A technician whose mic dies mid-job is stuck at the one moment the product is meant to help. |
| F6 | **The manager wait screen is a stopwatch of the wrong thing.** It counts from when the technician's screen mounted, on the phone's clock, so it restarts if the job is reopened. It shows no manager name, no "seen", no next step beyond "Tell the manager". | `WaitingView.tsx` comment; the `approvals` table has `decided_at` but no request time. | The longest idle moment in a job has the least information. |
| F7 | **Settings are split three ways and nobody says so.** Language is per person on the server. Microphone mode, sound, vibration, noisy and bright sun are per device in `localStorage`. First run is per person per device. A technician who changes phone loses all device settings and is not told. | `prefs.ts`, `firstRunKey`. | Surprising on a shared or replaced phone. Easy to fix with one line of text and, later, a server copy of two settings. |
| F8 | **Motion is limited to a pulsing mic ring and a skeleton shimmer.** Draft lines appear and disappear with no transition, so a correction ("only the sensor") is easy to miss on a small screen. Reduced motion is handled globally in `base.css`, which is good. | `tech.css`, `Basket.tsx`. | A change to what will be charged should be impossible to miss. |
| F9 | **Large screens.** At 1280 the technician app is a 34 rem column in a grey field with the full-width shell missing. Fine for a phone product, odd for an enterprise demo shown on a laptop. | Screenshot at 1280. | Judges will see it on a laptop. |

## 2. Question 1: the headers

### 2.1 What exists today

| | Technician | Manager | Ops |
|---|---|---|---|
| Component | `.tech-account-header` plus `TechHeader` | `.shell-header` | `.shell-header` |
| Height at 375 / 1280 | 69 + 50 = 119 px / same | 52 px | 52 px |
| Brand | Text "FieldSure", 17 px bold, no glyph | Glyph 26 px and "FieldSure" | Same as manager |
| Navigation | None. Back arrow only inside a job | One tab: "Approvals" | One tab: "Operations" |
| Avatar | 28 px initial in a 48 px hit area, name hidden below 640 px | Initial and name | Initial and name |
| Menu items | Name, role badge, language as plain text, "Language and device settings", Sign out | Name, role badge, Sign out | Same as manager |
| Language | Read-only text in the menu, changeable in the settings sheet | Not shown, not changeable | Not shown, not changeable |
| Status | Under the header, in the mic card: "Microphone off" | "Live updates" text in the page body | "Live updates: connected" in the page body |
| Safe area (notch) | Handled (`env(safe-area-inset-top)`) | Not handled | Not handled |
| Title | `h1` in a second bar: greeting, or client name with serial and job number | Page heading below the header | Page heading below the header |

### 2.2 Why it is inconsistent

1. The technician screen was built first as a standalone phone layout (a full-height flex column with a pinned action bar). The shell was added later for the other two roles and the technician was excluded on purpose (`App.tsx`: `user.role !== "technician"`).
2. When sign-out and language moved into a profile menu (technician consistency checkpoint), the profile was added as a new bar on top of the old title bar rather than merged into it. The plan said "one compact top header". The result is two.
3. `UserMenu` is shared, but the settings entry, the language line and the localised labels are wired only from `Tech.tsx`.

### 2.3 Proposal: one shell, role content in slots

One component, `AppShell`, with five slots. The bar is the same height, background, hairline, brand glyph, avatar and menu for every role. Only the contents of the slots change. See the mockup for all three roles at 375 and 1280.

| Slot | Technician | Manager | Ops |
|---|---|---|---|
| Leading | Brand glyph on home. Back arrow inside a job | Brand glyph | Brand glyph |
| Title | Wordmark on home. Client name over serial and job number inside a job (replaces the second bar) | Wordmark | Wordmark |
| Nav | None on phone | "Approvals" | "Operations" tabs stay in the page |
| Status | One chip, role specific. Technician: voice state (Listening, Paused, Offline). Manager: "2 waiting". Ops: "Live" | | |
| Account | Avatar and menu | Same | Same |

Rules:

- 52 px on manager and Ops, 56 px on the technician (one step larger for gloves, still one bar). Inside a job the title slot replaces the wordmark, so the technician header goes from 119 px to 56 px and the content gains 63 px.
- The glyph stays on every screen. It is the only brand element and costs 26 px.
- The profile menu is one component for all roles: name, role badge, **Language** (three buttons, saving state, "Changing language restarts voice" for technicians), **Device settings** (technician only, opens the sheet), Sign out with confirmation.
- Language for manager and Ops: show it read-only until their copy exists. Their screens are English strings today, so a language switch would do nothing there. Do not add a control that does nothing (see F3).
- Add `env(safe-area-inset-top)` to the shared bar.
- At 640 px and above the name shows next to the avatar for every role. At 1280 the technician column is centred under the full-width shell. A two-pane layout (job list left, job right) is optional and not proposed for the first pass.
- On a phone inside a job the status chip is the mic icon in a coloured circle with an accessible name. A word would squeeze the client name to two lines at 375 px (seen in the mockup). The voice chip directly under the bar carries the word. From 640 px the chip shows icon and word.
- The status chip is the one place the header carries live state. That answers "what is the agent doing" even when a sheet is open.

Effort S to M, risk low. No API change.

## 3. Question 2: why it is dull, and what to build

### 3.1 Audit

| Area | Today | Problem | Direction |
|---|---|---|---|
| Hierarchy | Four things compete on the job screen: two headers, the mic card, a prompt box, then the big button. The one thing that matters (what is on the order, and what is waiting) is last or missing | The eye lands on chrome | One header (section 2), then the Job brief (section 6), then the live state, then the action |
| Spacing | 4 px base, 8 px steps, good. Job cards are 90 px, the page below them is empty | Large dead area under two cards | Use the space for state (priority, coverage, what is waiting) not decoration |
| Type scale | 12 to 32 px. Body 17 px in comfortable density. h1 24 px | The scale is fine. The contrast between levels is flat: client name, serial and job number are all 15 to 17 px | Client name 20 px semibold, serial 17 px, job number and chips 13 px |
| Colour | Neutral greys, one blue, green for go, red for stop, amber for warn. Status chips use all four | Colour carries state well but the screen has no colour at rest, so state changes do not stand out | Keep the palette. Give each state one colour and one icon, and use the green and amber only for live state |
| Motion | Mic ring pulse, skeleton shimmer | Nothing moves when the order changes | Section 3.3, P3 and P4. Keep reduced-motion off switch |
| Empty state | "Nothing written yet" and an example phrase | Reads as an unfinished screen | Show the Job brief instead of an empty box. The example phrase becomes a small hint under the mic card |
| Loading | Skeleton on lists | Job screen shows nothing until context loads, then jumps | Reserve the brief's height with a skeleton |
| Errors | Red text for mic problems, banners for network | Text only, no action | Section 3.3, P8 |

### 3.2 What a technician with oily hands in a noisy plant needs

1. Targets at least 56 px high for anything used mid-job, 72 px for the main action (the system already uses 72 px for main actions and 48 px for others; raise the mid-job ones). Keep 12 px between targets.
2. One glance answers: Is it listening? Did it hear me? What is on the order now? Is anyone I am waiting for? What do I say next?
3. No small text for anything that changes money or approval.
4. No reliance on sound alone (a plant is loud) or vibration alone (iOS Safari has no vibrate, `cues.ts` already says so) or colour alone.
5. Nothing that needs two hands, a swipe, a hover or a long press.
6. A visible path when voice fails, without leaving the job.

### 3.3 Interactive elements

Each has the real state it reflects, one real example, effort and risk. "Real state" means a signal that exists today or a named gap.

| # | Element | What it does | Real state it reflects | Real example | Effort / risk |
|---|---|---|---|---|---|
| P1 | **Live voice chip** (replaces the mic card, also shown in the shell status slot) | One shape, five states: Offline, Listening, Hearing you, Agent speaking, Working on it. Colour, icon, word and motion each say the same thing. Level bars only while Hearing | Connection, `pttHeld`, `modelSpeaking` (playback started and done), local level. "Working on it" is derived: the technician stopped speaking (detector end) and no playback or transcript has arrived yet. It means "waiting for a reply", not "a tool is running". A true tool state needs a new server message (change request) | Gemini Live shows a compact bar with a waveform while you speak and collapses to a small orb when you leave the app, per an Android Central review and Android Authority teardown ([review](https://www.androidcentral.com/apps-software/ai/i-barely-use-chatbot-after-trying-new-gemini-live), [teardown](https://androidauthority.com/gemini-live-redesign-apk-teardown-3721755)). Press coverage disagrees on the exact design, so only the idea (a small always visible state shape) is borrowed | S, low |
| P2 | **Heard-as line with a check cue** | Under the chip, the last thing the technician said with numbers and units in bold ("2 kg of R410A"). If the server's own believability check fires (a legal but suspicious number such as 1 g of gas, `understanding/magnitude.py`) the line turns amber with "Check this number" and the agent already asks about it by voice. No percentage and no colour scale, because we have no confidence value to show | Transcript text from the `transcript` message (exists). The check flag needs a new field or message (frozen, change request). Without it the line shows text only | Apple dictation underlines words it is unsure about in blue and lets you tap them for alternatives, as those reports describe (user and forum reports of the blue underline, for example [MacRumors](https://forums.macrumors.com/threads/ios-dictation-cant-access-blue-underlined-suggestions.2100963); I did not find the current Apple support page). We copy the "mark the doubtful part, not the whole line" idea | S for the line, M for the check flag, medium |
| P3 | **Draft card that animates on change** | A changed line gets an amber side bar and a 250 ms highlight, then settles. A removed line shrinks out over 200 ms and leaves a one line strike-through "Valve removed" for 6 s. The total ticks to the new value. A screen reader hears "Line changed: 2 kg R410A" in a polite live region | `useDraft` updates; `draft.version` changes; compare lines between versions (a pure function) | Material motion guidance says a good sequence shows what was added or removed and adds focus to what matters ([Material choreography](https://m2.material.io/design/motion/choreography.html)). Material 1 and 2 pages are the source, I did not find the M3 page | S, low |
| P4 | **Manager decision panel** | Four labelled stages: Sent, Seen, Deciding, Decided. Name of the manager. Elapsed time from the server time of request. After 2 min: "Remind manager". After the limit: "Also sent to {second manager}" if the policy allows | Phase `AWAITING_APPROVAL` (exists). **Request time, seen, manager name and escalation do not exist in the read model.** `approvals` has only `decided_at`. Needs `approval_requested_at` and a manager display name on the draft view (change request) | PagerDuty: a responder who does not acknowledge before the escalation timeout is escalated to the next level, and acknowledging stops escalation but does not resolve ([PagerDuty incidents](https://support.pagerduty.com/docs/incidents)). The staged "who has it and what happens next" model is the borrowed part | M plus a change request, medium |
| P5 | **Cues: sound and haptic, with a visual twin** | Keep the existing eight cues (`cues.ts`). Add: (a) a 300 ms full-width flash of the state colour on every cue so it works when sound and vibration are both off or unavailable (iOS); (b) one longer pattern only for "confirm now" and "manager no"; (c) never play over the agent's voice (already true) | `useCueOnChange` already keys on phase, confirmation and problem | Zebra DataWedge gives a tone, a vibration and an LED flash on a successful decode, lets the tone use the alarm volume channel, and warns that frequent vibration wears the vibrator on a wearable ([DataWedge input workflow](https://techdocs.zebra.com/datawedge/11-3/guide/input/workflow/), [WS50 guide](https://docs.zebra.com/us/en/mobile-computers/wearable/ws50/ws50-ws50rfid-prg/data-capture/datawedge.html)). Three channels, not one | S, low |
| P6 | **Speaking while paused nudge** | If the mic is paused, or push to talk is not held, and the phone hears speech-level sound for 1 s, show "Microphone paused. Tap to talk." and play the listening cue once per minute | `mode`, `pttHeld`, local level (all exist) | ChromeOS notifies you when you talk while the microphone is muted, on Chromebook Plus devices ([Google help](https://support.google.com/chromebook/answer/14551342?hl=en)). I could not confirm the same prompt inside Google Meet itself | S, low |
| P7 | **Recovery card for mic and network** | Replaces the red text. Names the cause, says "Your draft is safe", shows one primary button and one fallback. Mic blocked: "Allow microphone" steps plus "Use buttons instead" (hands-free off, tap to talk is not enough without a mic, so the fallback is the draft card and tap confirm only). Network lost: "No network. Draft is saved. We will reconnect" with a visible retry counter. Mic lost (headset pulled): "Microphone stopped" with START. Typing a message is not offered until `T-13` exists | `errorCode` (permission, insecure, no_mic, mic_lost, network, server), `reconnecting`, `gaveUp`, `useOnline` (all exist) | Voice-directed picking systems (Honeywell Vocollect) treat microphone position and noise as a first class problem: patents describe prompting the worker to reposition the headset mic when the signal is poor ([patent US9236050B2](https://patents.google.com/patent/US9236050)). Same idea: say what is wrong and what to do | S for the card, L for typed fallback, low and high |
| P8 | **Job brief and moment cards** | Section 6 | `JobContext`, draft findings | Salesforce Field Service lets a technician review the service history for the address from the Overview pane before arriving, and the work order shows details in panes ([Trailhead](https://trailhead.salesforce.com/es/content/learn/modules/field-service-mobile/work-from-anywhere)). Dynamics 365 Field Service shows customer assets and service history per work order ([Microsoft Learn](https://learn.microsoft.com/en-us/training/modules/get-started-mobile-app/4-asset-service)) | M, low |

What is not proposed: a "confidence percentage", a typing indicator for the agent, confetti or sound on every line, or a wake word. None has a real signal behind it today.

Honest limit on the examples: Gemini Live, Apple dictation, PagerDuty, Zebra, ChromeOS, Salesforce and Dynamics are real products, but the pages I found describe features and not their measured effect on error rates. They show the pattern exists, not that it works for HVAC technicians. Section 8 says how to test it.

### 3.4 The live mockup

[technician-job-states.html](mockups/technician-job-states.html) shows six states side by side (brief before speaking, hearing, changed line, waiting for the manager, read-back, mic blocked) and one interactive phone with buttons that step the voice chip, change the draft and move the manager timer, so the motion and states can be judged without building them. It is a mockup. Its states are the proposal, not the data the app has today.

## 4. Question 3: settings audit

### 4.1 Every option, traced

Stored means where the value lives. Read means the code that uses it. "Does nothing" is checked by searching for any reader.

| Option | UI | Stored | Read | What it changes | Verdict |
|---|---|---|---|---|---|
| **Language** (hi-en, te-en, en) | First run and settings sheet buttons | `users.language` and `technician_profiles.preferred_language` (`db/repo/auth.py`), via the preferences route. Validated against `ALLOWED_LANGUAGES` | Web: `CopyProvider` (all technician text), `document.lang` (`App.tsx`). Server: `resume_summary` (language rule in the Live session prompt, `voice/socket.py`), `confirmation.py` (read-back template language), `voice/tools.py` (spoken notes for findings), `readback.py` | Screen text, what language the agent speaks, the read-back wording, number formatting of the read-back. Changing it closes the user's open voice sessions (`close_user_sessions`, reason `language_changed`) | **Works end to end.** Manager and Ops cannot change it, and their screens do not use it |
| **Microphone mode** (hands-free, push to talk) | Settings sheet | `localStorage` `fieldsure.prefs.micMode`, per device | `useVoice.ts` (sent in `hello`), `Tech.tsx` (sends `set_mode` live), `VoicePanel` (talk button), `voiceSession.ts` (sends audio only if listening or held). Server: push to talk sets `automatic_activity_detection.disabled=True` in `build_run_config` | Whether the browser streams all the time or only while held. Changes how the Live session is configured | **Works.** Per device only |
| **Noisy place** | Switch in settings sheet | `localStorage` `noisyPlace` | **Nothing reads it.** The text "noisy" in `VoicePanel` is the talk button hint shown for push to talk | Nothing | **Stored but ignored** |
| **Sounds** | Switch | `localStorage` `sound` | `cues.ts` through `getPrefs` | Whether tones play | **Works.** Never plays over the agent's voice |
| **Vibration** | Switch | `localStorage` `vibration` | `cues.ts` | Whether `navigator.vibrate` is called. No effect on iOS Safari (no vibrate API) | **Works on Android only.** The label does not say so |
| **Bright sun** | Switch | `localStorage` `brightSun` | `App.tsx` toggles `:root.bright-sun` | Black on white theme, 2 px borders | **Works** |
| **First run done** | Walk-through | `localStorage` `fieldsure.firstRun.<user id>` | `Tech.tsx` | Shows the walk-through once per person per device | Works. A new phone repeats it, which is acceptable |
| **Speaker or earpiece** | Does not exist | None | None | The audio route is chosen by the phone. `getUserMedia` asks for echo cancellation, noise suppression and auto gain, all fixed on (`audioEngine.ts`) | **No option and no signal.** The app cannot tell a headset from the loudspeaker |
| **Barge-in sensitivity** | Not exposed | Constants in `capture.worklet.ts`: threshold 0.04, 3 loud frames to start (60 ms), 25 quiet frames to end (500 ms) | `VoiceDetector` | Cuts the agent's speech when the technician talks over it | A fixed constant. It is where a noisy setting should act |
| **Server end-of-speech detection** | Not exposed | `build_run_config`: default automatic detection for hands-free, disabled for push to talk | Live API | When the model decides the technician finished | Fixed. The Live API has sensitivity and silence settings for this, but the browser cannot ask for them (`hello` has only `mode`) |
| **Phone number** | No UI | `technician_profiles` via the preferences route | Not used by the voice or web code I traced | Nothing visible | Stored, no reader and no UI. Not in scope here, listed for completeness |

Also found:

- **Per device versus per person is invisible.** Language follows the person, the five device settings follow the phone. The sheet mixes them in one list without saying so.
- **Hands-free hint text is long** (four sentences about pausing and ending the session) and sits in a 13 px muted paragraph in a sheet that a technician opens with one gloved thumb.
- **Button labels in the language fieldset are not equal width** ("Hands-free listening" wraps to two lines, "Push to talk" does not). Minor.

### 4.2 What each ignored or weak option should really do

Only changes that can be made safely and measured. The safety rule for all of them: **noise may make confirmation stricter or slower, never looser.** The confirm phrase, the 30 s window, the rule that playback must end before the window arms, and the version and hash binding stay exactly as the spec says.

| Option | Proposal | Safe? | How to measure |
|---|---|---|---|
| **Noisy place** | Rename to "Noisy place" with one line: "Talk button on. Harder to cut me off." When on: (1) default to push to talk (a visible, reversible change of `micMode`, not a hidden one; the consistency plan says do not force it, so ask once with a one tap "Use talk button?"); (2) raise the barge-in threshold from 0.04 to a tested higher value and start frames from 3 to 5, so machine noise does not cut the agent mid read-back; (3) show the tap confirm button at full size during the read-back instead of as the fallback; (4) never change the confirm phrase or window | (1) to (3) are browser only, no protocol change, no effect on money | Replay the noise programme (`design.md` section on noise, 5 profiles by 4 levels) with the threshold values and count false barge-ins and missed barge-ins per cell. No claim until that table exists |
| **Noisy place, server side** | Pass `noisy` in `hello` and have the server set the Live session's start and end of speech sensitivity lower and the silence duration longer for hands-free. Frozen: `docs/api.md` WebSocket messages. Needs a change request | Safe in principle. Longer silence makes replies slower and can cut a slow speaker in two | Same noise programme, plus time to first reply. Only ship if wrong-save rate stays at 0 of N and the median delay is acceptable |
| **Noisy place, measured instead of declared** | Replace the toggle by a 3 s "Room check": the app measures room level with the capture path it already has (`frameLevel` floor), shows "Quiet", "Loud" or "Very loud" and suggests push to talk once. Keep the toggle as a manual override. This is `T-17` from the implementation plan, still unbuilt | Safe, browser only | Compare the check with a handheld sound meter at three places. State the error |
| **Speaker or earpiece** | Do not add a toggle. A web page cannot reliably choose earpiece versus loudspeaker (iOS Safari gives no control, Android Chrome only partly through output selection). Instead: show a chip "Headset" when `enumerateDevices` and `devicechange` report one, and "Phone speaker" when not. On "Phone speaker", raise the barge-in threshold a step, because the agent's own voice can leak into the mic if echo cancellation is weak, and show "Speak close to the phone" once | Safe. The chip is information. The threshold change is browser only | Count self barge-ins (the agent cutting itself) with the phone on the table, speaker on, in the demo room |
| **Vibration** | Label "Vibration (Android)" and hide the switch on iOS. Pair every cue with the visual flash (P5) | Safe | Test on one iPhone and one Android |
| **Sounds** | Keep. Add "Alert volume" through the Web Audio gain, and route the two critical cues louder than the rest. Do not use the media volume if the phone is on silent: cannot be controlled from a web page, so keep the visual twin | Safe | Check audibility at 85 dB (plant level, assumed) with one phone |
| **Microphone mode** | Keep. Shorten the hint to one line and put "Say 'pause listening'" in the Help sheet | Safe | None needed |
| **Language** | Keep. Add a one line note "This follows your account on every phone". Do not offer languages the platform lists but we have not tested (`language-support.md` section 3) | Safe | Native review of the copy |
| **Per-device settings** | Add "These settings are for this phone" above the five switches. Later, store mic mode and noisy on the server per user so a new phone starts the same way. That is a schema change (frozen) | Safe | None |

## 5. Rules for the technician screen that this research asks for

These are the stable parts, so a coder can start from them:

1. The model proposes, the server decides. Every new element reads server state or the phone's own signals. None writes anything.
2. A card, chip or animation never carries the only copy of a fact. Everything it shows is also in the draft card or the details sheet.
3. Nothing that is pending ever fades (section 6.3).
4. Motion may help but never carries meaning. With reduced motion on, every change is a static highlight that stays until the next change.

## 6. Question 4: modal cards, scoring and fading information

### 6.1 What a technician actually needs on a job

| Need | When | Source today | Gap |
|---|---|---|---|
| Which unit, which client, which contract | Before and during | `client_name`, `serial_no`, `contract_id` in `GET /v1/jobs/{id}` | Contract has an id only, no name or end date |
| What the contract covers for each part | When a part is named | `coverage` list (`part_id`, `covered`) | None for the parts on the job |
| Repeat repair on the same part | When a part is named, and at approval | Rules engine finding (R06) with days since, but only after a draft line exists (`voice/spoken_notes.py`) | No read route for equipment history before a line is added |
| Equipment history (last visits, last parts) | Before speaking | None | New read route and a table query. Frozen `docs/api.md`. Change request |
| Parts and stock: van first, depot second, procurement last | When a part is named | `stock` list with warehouse kind | None |
| Spending: technician cap, client cap, estimate so far | When the total nears a cap | `tech_cap_paise`, `client_preapproval_cap_paise`, `estimate_paise` | None |
| What is waiting for the manager and why | After submit | Phase, finding codes (`WaitingView`) | Request time, manager name (section 3.3 P4) |
| The read-back and the confirm window | When armed | `draft.confirmation` | None |

### 6.2 How it appears

Three layers, in this order on screen:

1. **Job brief** (always there at the top of the job screen, 96 px). Two lines: "Sunrise Hospital · VRF-02" is in the header, so the brief shows: contract chip ("Contract C7"), a coverage line ("Covered: 4 of 5 parts. Not covered: R410A gas"), a stock line ("Van V-17: 5 kg gas. Transducer: depot only"), and, once the rules engine has a finding, a red-amber chip "Same part replaced 19 days ago". Before the first line is drafted this is the whole screen's content, so the screen is never empty. Tap opens the details sheet.
2. **Moment cards** (at most three, below the brief). When the technician names a part, a card for that part appears with its coverage, who pays, stock by place and any flag. Source: the draft line and `JobContext`, no model involved. The card is the visible twin of what the agent says.
3. **Pinned layer** (never moves, never fades): the approval state, the read-back, the confirm button, any error, any cap breach.

### 6.3 Scoring and fading, deterministic

A small pure function ranks cards. The model does not score anything.

| Signal | Points |
|---|---|
| Repeat repair flag on the part | +3 |
| Technician or client cap exceeded or within 10% | +3 |
| Part not covered | +2 |
| Stock short in the chosen source | +2 |
| Named in the last turn | +2 |
| Each 10 s since last mentioned | -1 |

Rules:

- Score 3 or more: the card stays at full size.
- Score 1 or 2: the card shrinks to a one line chip (250 ms).
- Score 0 or less: the card leaves the stack and stays one tap away under "Earlier". The information is never deleted, only moved.
- **A flagged card (repeat repair, cap) does not shrink until the technician taps "Got it" or the approval is decided.** Flags are exactly the facts a rushed technician skips.
- Anything in the pinned layer is outside the scoring and cannot be dismissed by time.
- With reduced motion on, nothing animates: cards swap place instantly and keep a visible "new" mark until the next change.
- A card that a screen reader is focused on does not shrink or move.
- At most three cards show. If more qualify, the three highest scores show and "2 more" is a button. A technician reads one card at a time.

What must never fade: the pending manager approval, the read-back text, the confirm button and phrase, the confirmation countdown, a voided approval notice ("Approval changed"), and any error that stops the job. These come from `stage` and `draft.confirmation` and are drawn above the moment cards.

### 6.4 State sketch

```text
Job opened          Brief only (contract, coverage summary, stock summary)
"Change the valve"  Brief + part card: Pressure transducer, covered, depot has 1, van 0
Flag from rules     Part card turns amber and pins: "Replaced 19 days ago. Manager must OK."
Submit              Pinned: "Waiting for manager Priya", other cards fade to chips
Approved            Pinned: "Priya said yes" for 6 s, then the read-back card takes over
Read-back           Pinned: read-back, confirm phrase, countdown. Moment cards hidden
Saved               Receipt replaces everything. Cards move to "Earlier"
```

## 7. Ranked proposals

Score is value to the owner's complaints and to the judges divided by effort. Risk is the risk of breaking a safety rule or a frozen contract.

| Rank | Proposal | Effort | Risk | Frozen file? | Why this rank |
|---|---|---|---|---|---|
| 1 | One shared shell and one profile menu (section 2) | S to M | Low | No | Direct answer to the header complaint, 63 px gained on every job screen |
| 2 | Job brief from existing context (section 6.2 layer 1) | S to M | Low | No | Fixes the emptiness (F1) using data already fetched |
| 3 | Hide or rename "Noisy place" and add the per-device note (section 4) | S | Low | No | Removes a false promise now. Honest before clever |
| 4 | Live voice chip with real states, also in the shell (P1) | S | Low | No | Answers "is it listening" everywhere |
| 5 | Animated draft card and changed-line marking (P3) | S | Low | No | Makes corrections visible, strongest demo effect |
| 6 | Recovery card for mic and network (P7, without typed input) | S | Low | No | Closes F5 for the cases we can handle |
| 7 | Moment cards with deterministic scoring (6.2, 6.3) | M | Low | No for stock, coverage, caps. Repeat flag before a draft needs a read route | Brings the "fading" idea the owner asked for |
| 8 | Noisy mode effects in the browser: talk button default prompt, barge-in constants, full-size tap confirm (4.2) | S to M | Medium | No | Real use of the setting. Must be measured before it is claimed |
| 9 | Cue visual twin and Android label (P5, P6) | S | Low | No | Covers iOS and loud rooms |
| 10 | Heard-as line (P2, text only) | S | Low | No | Shows what was understood. The check cue waits for a flag |
| 11 | Manager decision panel with stages (P4) | M | Medium | Yes: request time and manager name on the draft view | High value, blocked by a read-model change |
| 12 | Believability check flag to the browser (P2 second half) | M | Medium | Yes: WebSocket message in `docs/api.md` | Real confidence cue, needs voice owner |
| 13 | Server end-of-speech settings from `noisy` in `hello` (4.2) | M | Medium | Yes: `docs/api.md` | Measure first |
| 14 | Equipment history read route and card | M | Medium | Yes: `docs/api.md` | Fills the last gap in 6.1 |
| 15 | Typed and tap choices when the mic is gone (T-13) | L | High | Yes | Already planned in the earlier plan, still the right fix for F5 |
| 16 | Wide screen layout (F9) | S | Low | No | Demo polish |

## 8. How to test it with real technicians

Use the measurement plan in `technician-ux-review.md` section 12. Add for this research: (a) a 5 second test, show the job screen for 5 seconds and ask "which part is not covered, and is there a repeat flag", before and after the brief; (b) count unnoticed draft changes before and after the animation (say a correction and ask what changed); (c) time from "manager approved" to the technician reacting, with sound only, vibration only, visual flash only; (d) noise programme cells for any noisy mode threshold, with wrong saves reported as 0 of N and N shown. Do not publish a claim until the cell exists.

## 9. Where this disagrees with the earlier documents

- `technician-consistency-plan.md` section 4 asked for one compact header and got two bars. This document asks for one bar and says why (section 2.2).
- `technician-ux-review.md` section 7 gave the job screen four states and a pinned action bar, and that is built. It did not ask for job information before speaking. That is F1 here.
- `implementation-plan.md` T-17 (noise helper) is still unbuilt and is the right design for "noisy". This document keeps it and adds an honest short term step (hide the dead switch).
- The cues in T-5 are built and good. The addition is a visual twin and an Android only label, not new tones.
- `language-support.md` is not repeated. Its advice (claim three languages, test the rest) stands.

## 10. Accessibility checklist for the new elements

- [ ] Every target on the job screen is at least 56 px high, the main action 72 px, 12 px apart. The profile avatar hit area stays 48 px or larger.
- [ ] Contrast: every new text and icon pair is 4.5:1 or better, and 7:1 in the bright-sun theme. Add the pairs to `core/contrast.test.ts`.
- [ ] State is never colour alone. Each chip has an icon and a word.
- [ ] Voice chip: one `role="status"` region, polite, announces state words only. The level bars stay hidden from assistive technology (the existing `role="meter"` is fine, but keep it out of announcements).
- [ ] Draft changes are announced once, politely, in the user's language: "Line changed: ..." and "Line removed: ...". Not the animation.
- [ ] Reduced motion: every animation and fade is off, and the "changed" mark remains until the next change.
- [ ] No time limit on reading except the confirm window the server sets. The countdown is hidden from screen readers per second (already so), with one announcement at 10 s left.
- [ ] Moment cards that carry flags do not fade or move while focused, and need a tap on "Got it".
- [ ] `lang` is set on each switched piece of text, for example the Hindi and Telugu language names, and on mixed script copy (`LANG_ATTR`).
- [ ] Focus order in the shared shell: back or brand, title, status, avatar. Focus returns to the avatar after the menu closes and to the settings entry after the sheet closes.
- [ ] Safe area insets are respected top and bottom on notched phones.
- [ ] Text scales to 200% without clipping the header or the action bar. Names ellipsise, never overlap the avatar.
- [ ] Hi and Te line heights stay at 1.5 for headings and buttons (already in `base.css`).
- [ ] Sound is extra, vibration is extra, the visual flash is always there.
- [ ] Nothing needs a swipe, a hover or a long press.
- [ ] Both mockups were checked at 375 and 1280 for horizontal scroll: none.

## 11. New copy (needs native review)

Hinglish uses the same romanised style as `copy.ts`. Telugu is romanised Telugu with English words, as in the current `te-en` strings. All rows go on `native-review-list.md` when built. Placeholders like `{a}` are filled by the app.

| Key (proposed) | English | Hinglish (hi-en) | Telugu (te-en) |
|---|---|---|---|
| `briefTitle` | This job | Yeh kaam | Ee pani |
| `briefContract` | Contract {a} | Contract {a} | Contract {a} |
| `briefCovered` | Covered: {a} of {b} parts | Cover hai: {b} mein se {a} parts | Cover undi: {b} lo {a} parts |
| `briefNotCovered` | Not covered: {a} | Cover nahi: {a} | Cover ledu: {a} |
| `briefStockVan` | Van: {a} | Van mein: {a} | Van lo: {a} |
| `briefStockDepotOnly` | {a}: depot only | {a}: sirf depot mein | {a}: depot lo matrame |
| `briefRepeat` | Same part replaced {a} days ago | Yahi part {a} din pehle badla tha | Ee part {a} rojula mundu marchaaru |
| `briefGotIt` | Got it | Samajh gaya | Artham ayindi |
| `earlier` | Earlier | Pehle ka | Mundu ivi |
| `voiceWorking` | Working on it | Kar raha hoon | Chestunnanu |
| `voiceHearing` | Hearing you | Sun raha hoon | Vintunnanu |
| `heardAs` | I heard | Maine suna | Nenu vinnadi |
| `checkNumber` | Check this number | Yeh number check karo | Ee number check cheyandi |
| `lineChanged` | Line changed: {a} | Line badli: {a} | Line marindi: {a} |
| `lineRemoved` | Line removed: {a} | Line hata di: {a} | Line teesesaanu: {a} |
| `micPausedNudge` | Microphone paused. Tap to talk. | Mic ruka hua hai. Bolne ke liye dabao. | Mic aagindi. Matladataniki nokkandi. |
| `waitSent` | Sent to {a} | {a} ko bheja | {a} ki pampam |
| `waitSeen` | {a} has seen it | {a} ne dekh liya | {a} chusaaru |
| `waitDeciding` | {a} is deciding | {a} dekh rahe hain | {a} alochistunnaru |
| `waitRemind` | Remind manager | Manager ko yaad dilao | Manager ki gurtu cheyandi |
| `waitAlsoSent` | Also sent to {a} | {a} ko bhi bheja | {a} ki kuda pampam |
| `networkSafe` | No network. Your draft is saved. | Network nahi. Aapka draft safe hai. | Network ledu. Mee draft safe ga undi. |
| `micButtonsInstead` | Use the buttons instead | Buttons se kaam karo | Buttons tho cheyandi |
| `roomLoud` | The room is loud. Use the talk button. | Yahan shor hai. Talk button use karo. | Ikkada gola undi. Talk button vaadandi. |
| `roomQuiet` | The room is quiet. Hands-free is fine. | Yahan shaanti hai. Hands-free theek hai. | Ikkada prashaantanga undi. Hands-free sari. |
| `headsetOn` | Headset | Headset | Headset |
| `speakerOn` | Phone speaker. Speak close to the phone. | Phone speaker. Phone ke paas bolo. | Phone speaker. Phone daggara matladandi. |
| `deviceNote` | These settings are for this phone. | Yeh settings sirf is phone ke liye hain. | Ee settings ee phone ki matrame. |
| `languageNote` | Language follows your account on every phone. | Bhasha aapke account ke saath har phone par rahegi. | Bhasha mee account tho prathi phone lo untundi. |
| `vibrationAndroid` | Vibration (Android only) | Vibration (sirf Android) | Vibration (Android lo matrame) |
| `noisyPlaceNew` | Noisy place: talk button, harder to cut off | Shor wali jagah: talk button, beech mein kam katega | Gola unna chota: talk button, madhyalo takkuva aagutundi |

The existing spoken confirm phrases (YES CONFIRM, HAAN CONFIRM, AVUNU CONFIRM) are not touched.

## 12. Implementation plan, small tasks for another agent

Owner areas follow `AGENTS.md`. "Web" is `apps/web`. Each task is one commit or one small PR. Run `make web-lint` and `make web-test` before saying done. Add a positive and a negative test for each rule. Do not edit frozen files; the tasks that need one say "CR first" and end at a change request in `docs/change-requests.md`.

Order: Group A (no contract change, web only) can run now and in this order. Group B needs the owner's agreement. Group C is measurement.

### Group A: web only

| Task | Title | What to do | Files | Depends | Done when |
|---|---|---|---|---|---|
| UI-1 | Shared shell | Add `components/ui/AppShell.tsx` with leading, title, status, nav, account slots. Move `.shell-header` styles into it. Use it for manager and Ops. Add safe-area top. Keep `UserMenu` tests green | `AppShell.tsx`, `components.css`, `App.tsx` | none | Manager and Ops look the same as today at 375 and 1280. Axe and styles tests pass |
| UI-2 | Technician in the shell | Render technician screens through `AppShell`. Merge `TechHeader` into the title slot inside a job. Remove `.tech-account-header` and the second bar. Move the language entry and device settings entry into one `ProfileMenu` | `Tech.tsx`, `TechHeader.tsx` (delete), `tech.css`, `UserMenu.tsx` | UI-1 | One bar at 56 px, 63 px more content at 375, existing `Tech.test.tsx` updated and passing |
| UI-3 | Honest noisy switch | Hide the "Noisy place" switch until UI-9 lands, or rename and wire UI-9. Add `deviceNote`, `languageNote`, `vibrationAndroid`. Hide vibration switch on iOS | `MenuSheet.tsx`, `copy.ts` | none | No setting in the sheet without a reader. A test fails if a pref has no reader (grep style test) |
| UI-4 | Job brief | `components/tech/JobBrief.tsx` from `JobContext`. Skeleton with reserved height. Tap opens `DetailsSheet`. No model data | `JobBrief.tsx`, `Tech.tsx`, `tech.css`, `copy.ts` | UI-2 helps, not required | Job open shows contract, coverage, stock before speaking. Empty job never shows a blank screen |
| UI-5 | Voice chip | Rework `MicLevel` into one chip with five states. Add the derived "Working on it" state. Put the same chip in the shell status slot. Keep `role="status"` single | `MicLevel.tsx`, `voiceState.ts`, `AppShell.tsx` | UI-1 | Unit tests for each state. No state is shown that has no signal |
| UI-6 | Draft change animation | Pure function `diffLines(prev, next)` in `core/draftModel.ts`. `Basket` marks changed and removed lines. 250 ms highlight, 200 ms removal, live region message. Reduced motion shows a static mark | `draftModel.ts`, `Basket.tsx`, `tech.css`, `copy.ts` | none | Tests for added, changed, removed and unchanged. Reduced motion test |
| UI-7 | Recovery card | Replace the red text for `errorCode` and `reconnecting` with a card: cause, "draft is safe", one primary button, one fallback. No typed input | `Tech.tsx`, new `RecoveryCard.tsx`, `copy.ts` | none | Each `ErrorKind` has a card and a test. Wording reviewed natively |
| UI-8 | Cue twin | Add the 300 ms colour flash to every cue, independent of sound and vibration. Add the paused-microphone nudge (P6) | `cues.ts`, `hooks.ts`, `tech.css` | UI-5 | Flash shows with sound and vibration both off. Nudge fires once per minute at most |
| UI-9 | Noisy mode, browser side | Ask once "Use talk button?" when on. Raise barge-in threshold and start frames when on or when the route is "Phone speaker". Show tap confirm at full size during read-back | `Tech.tsx`, `capture.worklet.ts` (constants passed in a message), `audioEngine.ts`, `ReadbackCard.tsx` | UI-3, UI-10 | Constants come from one table. Tests for on and off. The confirm phrase and window are unchanged and tested unchanged |
| UI-10 | Room check | 3 second level check with `frameLevel`, result Quiet, Loud, Very loud, suggests push to talk once. Audio route chip from `enumerateDevices` and `devicechange` | new `RoomCheck.tsx`, `audioRoute.ts` | none | Works when permission is refused (shows nothing). Tested with fake devices |
| UI-11 | Moment cards | Pure `scoreCard()` and `visibleCards()` with the table in 6.3. Cards for parts from the draft and `JobContext`. Flagged cards need "Got it". Pinned layer outside scoring | new `core/cards.ts`, `MomentCards.tsx` | UI-4 | Table-driven tests for every row of the scoring table. A test that pinned items never leave |
| UI-12 | Heard-as line | Show the last user transcript with numbers and units bold. Text only, no confidence | `Tech.tsx`, new `HeardAs.tsx` | none | Tested with Hinglish and Telugu transcripts. Non-speech markers hidden as today |
| UI-13 | Home and wide screens | Job cards with a coverage and priority chip and a calm empty state. Centre the column and show the shell full width at 1280 | `HomeView.tsx`, `JobCards.tsx`, `tech.css` | UI-2 | No horizontal scroll at 375 and 1280 |

### Group B: needs a change request (owner approves)

| Task | Title | CR content | Owner |
|---|---|---|---|
| UI-14 | Manager wait data | Add `approval_requested_at` and the manager's display name to the draft view in `docs/api.md`. Then build the four stage panel (P4) and the reminder button | Core, then Web |
| UI-15 | Believability flag | One WebSocket message `check_value` (part, spoken value) sent when `magnitude.py` flags a value. Then the amber heard-as line | Voice, then Web |
| UI-16 | Agent state | Optional message `agent_state: working|speaking|idle` so the chip can show a real tool state | Voice, then Web |
| UI-17 | Equipment history | Read route and one query for the last visits and parts on a serial. Then a history card | Core, then Web |
| UI-18 | Server noisy mode | `noisy` field in `hello` mapped to Live detection sensitivity and silence time | Voice, only after UI-19 shows it helps |
| UI-20 | Typed choices | Already `T-13` | Web and Voice |

### Group C: measurement

| Task | Title | What to do |
|---|---|---|
| UI-19 | Noise cells | Run the noise programme with the UI-9 constants and, if UI-18 exists, with and without it. Record per cell: wrong saves out of N, missed barge-ins, false barge-ins, time to first reply. Put the table in `docs/runbook.md` |
| UI-21 | Five second test | Run the test in section 8 on 5 technicians or stand-ins, before and after UI-4 and UI-6. Record in `docs/ux/` |

## 13. Notes for the next reader

- The throwaway database and servers started for this research (`tech_ui_research`, Core on 8137, fake voice on 8788, Vite on 5199) were stopped and the database dropped. To repeat the run, follow `docs/runbook.md` with `DEMO_LOGIN_ENABLED=true` and your own database name.
- Not verified: how the agent sounds, live hearing and speaking states, the read-back and manager wait screens in a browser, anything on a real phone, and the exact current Material 3 motion numbers.
- Search results used for the examples are linked inline. Their authors describe the features. None of them measured the effect on a field technician.
