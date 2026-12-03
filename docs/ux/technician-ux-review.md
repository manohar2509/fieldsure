# Technician UX review and redesign

Date: 4 Dec 2026. Scope: the technician surface first, then login and first run. Manager and ops are in `manager-and-ops-ux.md`. The change list is in `implementation-plan.md`.

## 1. How this was done, and what it can and cannot show

- I read the web app (`apps/web/src`), the voice prompt and reducer (`services/core/voice`), the read-back templates (`services/core/domain/readback.py`), the rules and tool replies, and the specs.
- I ran Core and the web app on a private database (not the shared dev database), walked the hero job in the built-in browser at 375x812 for Ravi (T-17), Priya (M-03) and Ops (O-01), and measured the DOM.
- The browser pane blocks the microphone ("Start talking" ends with "Microphone permission was refused"). So I could not talk to the agent. To produce the draft states I drove the same Core tool functions the voice agent calls (`apply_draft_patch`, `validate_draft`, `choose_option`, `request_approval`, `prepare_confirmation`, `propose_cancellation`) from a throwaway script, and watched what the technician screen did. The words the agent would speak come from the prompt, the tool replies and the server read-back, not from a live Gemini run. Every claim about live speech below is marked "to verify live".
- Screenshots were taken during the walk (labels S1 to S12 below). They are not committed, to keep the repository clean. The evidence given for each problem is an exact string, a measured size or a code location, so it can be checked again in ten minutes.
- No Gemini calls were made. All processes I started were stopped and the private database was dropped.

Screenshot labels used below: S1 login, S2 jobs and mic panel (job list plus "Microphone off"), S3 draft v1 below the fold, S4 manager review pending banner, S5 manager list (375px), S6 manager card with horizontal overflow, S7 manager after approve, S8 read-back card with "Confirm version 6", S9 post-commit scope and receipt, S10 cancellation read-back with "Confirm version 1", S11 ops timeline, S12 ops job panel.

## 2. Executive summary

The owner is right that the technician screen is hard and takes too many touches. The surprise is where the touches go. On the happy voice path there are only about 3 taps. The cost is somewhere else:

1. **The thing the technician must look at is always below the fold.** The page is one long scroll: job list, language select, job header, a voice panel with mode radios, a reservation panel, the read-back card, the receipt, then the draft. Measured page height at 375x812: 1214 px with a first draft, 1515 px at read-back, 2172 px after commit (2.7 screens). The read-back card and its Confirm button sit about 1.3 screens down. A technician who must tap to confirm has to scroll first, with one hand, while the 30 s window runs.
2. **The screen speaks in system words, the agent speaks in sentences.** "Confirm version 6", "Version 5 · hash ef29f43d", "DEPOT-MADHAPUR", "RF-410A · V-17", "2000 g", "Customer pays" on a cancelled line, phase chips such as "Reading back" and "Manager review pending".
3. **The agent asks for things it could default, and asks too much in one breath.** The rules engine blocks a draft until every line has a source (R07). In my run, after the gas quantity was corrected, gas still had no source and the only in-stock source was the van. The agent must ask about it or guess. The spoken hero script has no gas-source turn, so this is an extra turn the script hides. The sensor sentence in the script carries four facts in one go.
4. **The read-back is 37 words, mixed language, and written for a log, not for an ear.** "Final: repair ki manzoori. 1 Pressure transducer, covered, from Madhapur depot. 2 kg R410A refrigerant gas, charged, from Van 17. Customer ka charge ₹6,400. Repair abhi poora nahi hua hai. Confirm karne ke liye "haan confirm" boliye." About 15 seconds at normal speech. The English connective words ("covered", "charged", "from") sit inside Hindi and Telugu sentences.
5. **The only accepted spoken confirmation is the exact phrase "haan confirm".** "Haan", "ok", "haan ji", "theek hai", "haan confirm kar do" are all refused on purpose (`understanding/phrases.py`, `matches_confirmation`). The technician is never told why nothing happened. The safety design is right; the teaching and the recovery around it are missing.
6. **Dead ends and no recovery buttons.** A closed or expired read-back card shows "This confirmation is closed or expired. Request a fresh read-back." with a disabled Confirm and no button to ask for it. A dropped voice socket shows "Microphone off" and the technician must tap Start talking again (`voiceSession.ts` has no reconnect). The session closes after 120 s without activity (`IDLE_TIMEOUT_S`), which can happen while waiting for a manager (to verify live).
7. **Tiny controls next to big ones.** Language select 149x19 px, mode radios 13x13 px, "Technician" nav link 83x28 px. Everything else is 44 px high, which is the minimum, not a glove size. Approve and Reject on the manager card are the same blue, 8 px apart.
8. **No cues beyond the screen.** No haptics, no sounds, no screen wake lock, no live regions for status, no theme colour, no manifest. In a plant room the technician cannot hear a quiet chime and cannot see a phone that has gone dark.

The redesign keeps every safety step. It changes what the technician sees and does:

- One screen per job with four visible states and one big action at the bottom, in thumb reach.
- The agent speaks short sentences and never asks what it could default. Reasons for manager approval go on the screen, not into the speech.
- The read-back is about 20 words, in one language, with numbers as words, and a screen card that matches it line for line.
- The confirm button is pinned to the bottom of the screen the whole time the window is open. The phrase "haan confirm" is on the screen as a big chip while the window is armed.
- Haptics and earcons mark: manager answered, confirm now, saved, problem.
- Every dead end has one button: "Phir se sunao", "Dobara jodo", "Manager ko yaad dilao".

## 3. Measured counts: current vs proposed

Scenario: the hero job (spec section 3.1): request (valve, sensor, 3 kg gas), barge-in correction (valve not needed), Telugu-English correction (2.5 kg), source choice (depot), manager approval, correction after approval (2 kg), second approval, read-back, "haan confirm", receipt, then cancel the gas, read-back, "haan confirm".

How the numbers were produced. "Taps" and "heights" were measured in the walk. "Scrolls" come from measured page heights: ceil((height - 812) / 600) per look at the bottom, and I assume the technician looks at the draft or card after each change. "Spoken turns" are counted from the spec script plus the gas-source turn I found. Agent speech units and words are estimates from the prompt, rule messages and templates, at an assumed 2.5 words per second. They must be re-measured on a live run (section 12).

| Measure | Current | Proposed |
|---|---|---|
| **A. Happy voice path, signed in, mic already allowed** | | |
| Taps to start talking | 1 (Start talking, 122x44 px, y=577) | 1 (big Start, full width, bottom) |
| Mode or setting taps | 0 | 0 |
| Scrolls to see draft, read-back, receipt | about 8 | 0 |
| Total touches | about 9 | 1 |
| Screens (route or full-screen states) the technician sees | 1 long page, 4 distinct vertical regions | 6 short states on one screen |
| **First sign-in of the day, extra** | login tap 1 (demo), Google flow est. 2 to 3; mic permission 1 | login 1 to 2 once per 30 days (see section 9); mic permission 1 once |
| Spoken turns by the technician, hero (script) | 8, plus 1 for the gas source = 9 | 8 |
| Spoken turns, a typical job with no corrections and no cancel | 4 (request, source, gas source, confirm) | 3 (request, source, confirm) |
| Agent speech units, hero | about 13 to 14 | 10 or fewer |
| Words in one read-back | 37 (repair), 36 (cancel) | 20 or fewer |
| Time to hear one read-back at 2.5 words per second | about 15 s | about 8 s |
| Facts in the longest non-read-back agent sentence | 4 (spec 0:33 line) | 2 |
| **B. Noisy plant room, push to talk** | | |
| Taps to switch to push to talk | 1 (radio 13x13 px, only after connecting) | 0 after the first time (remembered per user), 1 the first time |
| Holds, one per utterance | 8 | 8 (hold or tap-to-talk, tap again to send) |
| Scrolls | about 8 | 0 |
| Total touches | about 18 | 9 (first time) or 8 |
| **C. Tap fallback for both confirmations** | | |
| Taps to confirm | 2 | 2 |
| Scrolls to reach the Confirm button | about 4 (card is 1.3 screens down, then the page grows 700 px after commit) | 0 (pinned) |
| Total touches | about 15 | 3 |
| **D. Recovery** | | |
| Dropped connection: taps to resume | 1 plus repeating the last sentence | 0 (auto reconnect), 1 if it fails twice |
| Expired or closed read-back: how to get a new one | speak a request, no button | 1 tap, "Phir se sunao" |

Notes on honesty: the technician's happy-path taps are not the main cost today. If the owner's testers say "too many touches", the most likely causes are scrolling to the card, switching to push to talk with a 13 px radio, restarting a dropped session, and tapping Confirm after the voice path failed. The measurement plan (section 11) separates these.

## 4. Ranked problems with evidence

Severity: P0 blocks or endangers a job in the field, P1 slows or confuses most jobs, P2 polish that matters in sun, noise or gloves.

### P0

**P0-1. The decision is below the fold.** Evidence: `apps/web/src/screens/Tech.tsx` renders, in order, `JobList`, `VoicePanel`, `ReservationCard`, `ReadbackCard`, `ReceiptPanel`, `DraftCard`. At 375 px wide the read-back card started at about y=1000; page heights 1214, 1295, 1515, 2172 px (S3, S4, S8, S9). The draft the technician is correcting is the last card on the page.

**P0-2. The tap fallback is hard to reach and has a dead end.** Evidence: `ReadbackCard.tsx` shows "This confirmation is closed or expired. Request a fresh read-back." with a disabled button and no way to request one (code: the `!ready` branch of the status line). `VoicePanel.tsx` banner: "Voice confirmation did not go through. Review the server read-back card below before tapping to confirm." The card is "below" and nothing scrolls to it. Any noise burst during the read-back closes the window (`reducer.py`: "During READING_BACK any new speech closes the window").

**P0-3. Unexplained exact-phrase confirmation.** Evidence: `phrases.py` accepts a small fixed list ("haan confirm", "avunu confirm", "yes confirm" and script variants) and rejects "haan", "haan confirm kar do", "do kilo haan confirm". Nothing on the screen shows the phrase while the window is armed. The spoken ending is `Confirm karne ke liye "haan confirm" boliye.` once, at the end of 37 words. A technician who says "haan ji" gets silence.

**P0-4. Voice session loss during the manager wait.** Evidence: `reducer.py` `IDLE_TIMEOUT_S = 120.0` closes the session when there is no open window and no activity; `voiceSession.ts` has no reconnect and `VoicePanel.tsx` goes back to "Start talking". Approval often takes longer than two minutes. Whether manager events reset `last_activity` while the technician is silent is to verify live. If it closes, the injected "approval granted" has nobody to speak to.

### P1

**P1-1. Hidden system words.** Evidence (exact strings): "Confirm version 6" (`ReadbackCard.tsx`), "Confirm version 1" on a cancellation (S10), "Version 5 · hash ef29f43d" (`DraftCard.tsx`), "PT-01 · DEPOT-MADHAPUR", "RF-410A · V-17", "2000 g", "Reading back", "Manager review pending", "Authorisation receipt", "Receipt OP-d6839eef-f7a9-4183-b41f-64925f3254df", "ERP sync is pending", "Attempts: 0", "Authorised scope remaining", "Unused, undispatched", "Used or dispatched".

**P1-2. A cancellation looks like a charge.** Evidence: the cancellation draft table (`DraftCard.tsx`) keeps the column header "Customer pays" and shows "₹6,400.00" for the cancelled gas (S10, S9). After saving, the page still shows "Authorised scope remaining ... Customer estimate: ₹0.00 ... If the customer declines unused quantities, tell the voice assistant ..." which is instructions after the job is done.

**P1-3. Avoidable questions.** Evidence: `validate_draft` on my v3 returned R07 blocks "Choose an available source for PT-01" (options depot, procurement) and "Choose an available source for RF-410A" (options `RF-410A@PROCUREMENT`, `RF-410A@V-17`). The van is the only source with stock. The prompt says the model passes `warehouse_id` "only if named" (`LineIn.warehouse_id`). Each source choice is a new version (my run: v4 after depot, v5 after gas source, v6 after the 2 kg correction), so the user never sees v4 as in the script. The spoken script (spec 0:33 to 0:50) has only the sensor choice. Also R08 (technician cap) triggers manager approval, not only the 19-day repeat; the script line mentions only the repeat.

**P1-4. The read-back is long and mixed.** Evidence: section 6. Template strings in `readback.py`: `"{qty} {part.name}, covered|charged, from {warehouse}"` is English in every language; hi-en opens "Final: repair ki manzoori" (formal Urdu word, and "Final:" is English); te-en "Final: repair anumathi".

**P1-5. Job list noise.** Evidence: the list shows WO-4301 "Repair authorised · v1" first, then WO-4412 "No draft yet" or "Drafting · v1", then WO-4420. Each is a 343x72 px button. `Tech.tsx` picks the first `open` job; if two jobs are open the technician may be on the wrong job without noticing (the header is small grey "Asset VRF-02"). Job rows show phase names and "v1".

**P1-6. Mic state and mode.** Evidence: `micLabel` returns "Microphone off", "Listening", "Speaking", "Interrupted", "Push to talk", "Push to talk: talking". Text only, no colour or animation requirement, no sound. The two modes are radio buttons inside a fieldset disabled until connected (`VoicePanel.tsx`), 13x13 px.

**P1-7. Waiting has no face.** Evidence: while the manager decides, the screen shows a small yellow banner inside the draft card: "Manager review pending. Nothing is committed until the manager decides." The draft card is last on the page. No elapsed time, no manager name, no sound when the manager answers (the `approval.decided` event only queues an injection for the model).

### P2

**P2-1. Controls too small or too close.** Measured: select 149x19, radios 13x13, nav link 83x28, "Sign out" 94x44 at the top right (a mis-tap there ends the session; there is no confirm). Buttons use `min-height: 2.75rem` (44 px). Buttons have no horizontal gap rule for adjacent pairs beyond 0.5 rem.

**P2-2. Sunlight and gloves.** Evidence: `styles.css`: muted text `#5b6573` on `#f6f7f9` (contrast about 5.6:1, fine indoors; thin 16 px regular text is weak in glare), primary `#0b5cad`. Body font 16 px. No dark or high-contrast mode, no large-text option.

**P2-3. Numbers.** Evidence: `formatRupees` shows "₹9,600.00" with paise decimals everywhere. Quantity "3000 g" instead of "3 kg". The read-back already writes "2 kg", so screen and voice disagree.

**P2-4. Language lives on the job screen.** The "Voice language" select (149x19) is above the job list on every visit. It is a once-in-a-lifetime setting.

**P2-5. Login.** S1: a card titled "Sign in to FieldSure" with "Access is provisioned by your Ops administrator. Sign in with your invited Google account." and demo buttons labelled "Ravi (T-17 · Technician · hi-en)". A reload after a database reset lands on login. Signing in as the wrong persona is one mis-tap away (I did it once: Suresh, who has no jobs, sees only "No jobs to show." with no next step).

**P2-6. Not an installable app.** No manifest, no icon, no theme colour, no wake lock. On a phone the page opens in a browser tab with the address bar.

## 5. Principles for the redesign

1. One job, one screen, one question, one big action. Everything else is a swipe or a menu away.
2. The bottom third of the screen is the only place the technician must touch. Primary action there, full width, 72 px high or more. Other buttons 56 px high or more, at least 12 px apart.
3. The agent says the minimum. The screen carries the detail. Reasons are on the screen. The agent explains only if asked ("kyun?").
4. Never ask what you can default. Always show the default on screen and in the read-back. Never default to a source with a delay (procurement).
5. Safety steps stay and become more visible: manager approval, read-back, fresh confirmation, receipt. Hiding internals does not hide these steps.
6. Say what to say. While the window is armed, show the exact phrase in large type.
7. Every state has a way out by tap and by voice.
8. Cue in three channels: screen, sound, vibration. No cue depends on one channel.
9. Plain words in the user's language, English part names, numbers as the technician says them.

Grounding for target sizes: WCAG 2.2 SC 2.5.8 (AA) sets 24x24 CSS px as the minimum; SC 2.5.5 (AAA) sets 44x44; Material Design recommends 48 dp (W3C Understanding "Target Size (Minimum)", https://www.w3.org/WAI/WCAG22/Understanding/target-size-minimum.html; Smashing Magazine, "Getting To The Bottom Of Minimum WCAG-Conformant Interactive Element Size", July 2024). None of these gives a glove size. The 56 and 72 px figures above are my design judgement for gloved thumbs and must be tested with real gloves (section 11). I did not find a sourced glove-specific number in one search and I do not invent one.

## 6. Conversation analysis

### 6.1 What the agent does today (from prompt and tools)

Prompt (`prompt.py`): "Speak briefly", "Say part names in English", "Ask one clarifying question at a time", "Speak any read-back text exactly as given", "When a message starts with [system], call the tool it points to before you speak." Good rules. Gaps:

- No length limit and no language rule beyond "technician's language", so the sentence shape is left to the model.
- Rule messages reach the model in English with ids: "PT-01 was replaced on WO-4301, 19 days ago", "Visit charge exceeds technician authority", "Choose an available source for RF-410A". The model translates and decides how much to say.
- After an event such as approval, the model must call a tool before it speaks ("call get_operation_status before speaking, then prepare_confirmation if allowed", `reducer.py` `_on_domain`). That is two tool calls of silence between the manager's tap and the first word. Latency to verify live (the spec budget for filler is "only when tools are expected to take more than about 700 ms", spec 10.3).
- Nothing tells the model how to handle: a misheard word, silence, noise, a refusal to confirm, a repeated question, or "kya bola?".

### 6.2 Turn by turn, current

Technician turns (T) and agent speech units (A) for the hero. A units are estimates; the first and the read-back are certain.

| # | Who | What | Problem |
|---|---|---|---|
| 1 | T | "Expansion valve aur pressure sensor dono badalna hai, aur teen kilo gas bhi lagega." | Fine. Long utterance is natural. |
| 2 | A | Acknowledges lines | Echoing the whole list costs 5 to 8 seconds; the screen could show it. |
| 3 | T | "Ruko ruko, valve theek hai, sirf sensor." | Barge-in. Correct design. |
| 4 | A | Ack | |
| 5 | T | "Gas rendunnara kilo, three kaadu." | Telugu-English. Needs the normaliser; verify live. |
| 6 | A | Ack plus the rule sentence: "Sensor covered hai, par 19 din pehle badla tha, manager review chahiye. Madhapur depot mein ek hai, ya procurement mein do din. Depot se reserve karun? Gas ₹8,000, client limit ke andar." | Four facts, one question at the end, a number that the technician does not need to decide anything. |
| 7 | A or T | Gas source question | Not in the script; the rules block until it is answered. |
| 8 | T | "Haan, depot se lo." | |
| 9 | A | "Manager ko bhej diya." | Good. Short. |
| 10 | wait | Manager approves | The technician sees a yellow banner at the bottom of the page. |
| 11 | A | Read-back (37 words), injected | |
| 12 | T | "Ruko, gas sirf do kilo chahiye." | Correction after approval. Right design. |
| 13 | A | "Do kilo, ₹6,400 ... purani approval alag quantity ke liye thi. Nayi approval bhej di." | Long. The technician only needs: "new approval sent". |
| 14 | wait | Second approval | |
| 15 | A | Read-back again, 37 words | The technician hears the same list a second time. |
| 16 | T | "Haan confirm." | |
| 17 | A | "Repair authorize ho gaya. Sensor aur gas reserve hain. Repair abhi complete nahi hua." | Fine. |
| 18 | T | "Client ne gas mana kar diya, gas cancel karo." | |
| 19 | A | Cancel read-back (36 words) | |
| 20 | T | "Haan confirm." | |

### 6.3 Recovery behaviour, as designed today

| Situation | Today | Gap |
|---|---|---|
| Misheard word | Resolve through `resolve_part`; a mismatch becomes `CLARIFY` or `UNKNOWN_PART` and the model asks. | No rule for how to ask: it should offer the two best options by name and wait for "pehla" or "doosra" or a tap. |
| Noise during read-back | Any new speech closes the window (READING_BACK). | Cough or machine noise forces a full read-back repeat. Barge-in detector needs a few loud frames (`voiceDetector.ts`) but the threshold is a constant; no noise calibration. |
| Silence after read-back | Window waits 30 s armed (`CONFIRM_WINDOW_S`), then expires. | The screen shows no countdown. No prompt like "Haan confirm bolna hai ya Change". |
| Wrong confirmation words | Refused silently. | No spoken or visual hint. |
| Interruption | Playback is flushed on the device first, the server is told after. | Good. Keep. |
| Stale draft or turn | `STALE_VERSION`, `STALE_TURN`, `ILLEGAL_STATE` reach the model, which "reads it and continues". | The technician may hear nothing or a long explanation. Needs a one-line spoken rule. |
| Manager rejects | Injected "[system] manager rejected v5: <reason>". Phase goes back to DRAFTING. | Wording of what the technician can do next is left to the model. The screen shows nothing different. |
| Waiting for manager | Banner only. | No time, no name, no cue. |
| Dropped connection | `closed`, "Microphone off", manual restart. | Draft state is safe on the server, but the technician does not know that. |

### 6.4 Proposed agent behaviour

Rules to add to the prompt (Voice owner, `prompt.py`; the prompt is not a frozen file):

1. Maximum 12 words per sentence, maximum 2 facts per sentence. Read-back text is the only exception (about 20 words).
2. Do not repeat what the technician just said. Do not list the draft after a change. Say one acknowledgement, 2 to 6 words: "Theek hai, valve hata diya."
3. Never speak rule codes, versions, ids or ₹ amounts that are not in the read-back. Reasons for manager approval go on the screen; speak one short reason only if asked.
4. If a tool reply offers exactly one source with stock (not procurement), the server has already chosen it. Do not ask. (Needs the Core change in the plan.)
5. Ask only questions with 2 or fewer options, name the options, and say the default first: "Sensor depot se? Madhapur mein ek hai."
6. If nothing was understood, say "Phir se bolo" once. After a second failure, say "Thoda dheere, ek ek part bolo." After a third, suggest the hold-to-talk button.
7. While waiting for the manager, stay silent. When the manager answers, say one line, then the read-back.
8. When a correction cancels an approval, say it in one sentence.
9. After the technician says "kyun?" or "kya hua?", explain in at most 2 sentences.
10. If the technician says something close to confirm ("haan", "ok", "theek hai", "haan ji") while a window is armed, say once: `"Haan confirm" bolo, ya screen pe hara button dabao.` Never treat it as confirmation. This is allowed because `matches_confirmation` stays strict and the reply creates no commit. It needs the reducer to give the model a hint event; if that is not possible, the screen chip does the teaching.

## 7. The redesigned technician flow

### 7.1 Layout rules

- Portrait phone, one hand. Three zones:
  - Top (about 20 percent): job name, state line, connection dot. Read only.
  - Middle (about 50 percent): the basket: what is on the order in plain words, plus one line of what is happening.
  - Bottom (about 30 percent): the one action. Thumb zone. Primary button full width, 72 px high or more, 16 px from the screen edge.
- The page does not scroll in the main flow. If the basket has more than four lines, the middle zone scrolls inside itself and a count shows ("+2 aur").
- One accent colour for "go" (green, about #0a7d32 on white, text 20 px bold). Warning amber, stop red, neutral dark blue. State is never shown by colour alone: each state has an icon and a word.
- Body text 18 px minimum, line text 20 px, read-back card 22 px, amounts 28 px bold. Dark text on white, 7:1 contrast for primary text (AAA), 4.5:1 minimum for the rest. A "Bright sun" switch in the menu goes to pure black on white with thicker borders.
- Menu is a single button at the top right, 56 px, opening a bottom sheet with: language, noisy place (hold to talk), sound and vibration, sign out (with confirm), help.

### 7.2 States and wireframes

Width is 24 characters, about one phone. Each wireframe shows what is on screen. The agent line is quoted under each. Spoken lines are Hinglish; the copy deck in section 10 has all three languages.

**State 1. Home (one open job)**

```
+--------------------------+
| FieldSure      (o)  [=]  |
|                          |
|  Aaj ka kaam             |
|                          |
|  +--------------------+  |
|  | Sunrise Hospital   |  |
|  | VRF-02 cooling     |  |
|  | Job 4412           |  |
|  +--------------------+  |
|                          |
|  Doosre kaam (1)  >      |
|                          |
|                          |
|  +--------------------+  |
|  |   [mic]  SHURU     |  |
|  +--------------------+  |
+--------------------------+
```

- Only open jobs, the most recent on top, past jobs under "Purane kaam". Job id is small. If more than one job is open, a card for each (each at least 96 px) and no auto-start.
- One tap on SHURU starts the voice session and goes to State 2. The first time, the browser asks for the microphone (one more tap on the browser prompt, after the first-run explanation in section 9).

**State 2. Ready and listening**

```
+--------------------------+
| < Sunrise  VRF-02    [=] |
| (o) Judi hui hai         |
|                          |
|        ((  mic  ))       |
|        Boliye            |
|  "Valve badalna hai"     |
|                          |
|  Abhi kuch nahi likha    |
|                          |
|                          |
|  +--------------------+  |
|  |  [mic]  ROKO       |  |
|  +--------------------+  |
+--------------------------+
```

- A slow ring around the mic. Under it, one example in the user's language for the first three sessions only.
- Agent says nothing until spoken to. First session: one line, "Boliye, kya badalna hai?".
- Bottom button stops the session. Hold to talk mode shows "DABAKE BOLO" instead (section 7.4).

**State 3. Basket updating (agent heard and wrote)**

```
+--------------------------+
| < Sunrise  VRF-02    [=] |
| (o) Likh raha hoon...    |
|                          |
|  +--------------------+  |
|  | 1  Valve           |  |
|  |    covered         |  |
|  | 1  Pressure sensor |  |
|  |    covered         |  |
|  | 3 kg  Gas          |  |
|  |    aap charge: 9,600|  |
|  +--------------------+  |
|  Galat? Bol do ya dabao  |
|                          |
|  +--------------------+  |
|  |  [mic]  BOLO       |  |
|  +--------------------+  |
+--------------------------+
```

- Basket lines are 64 px high, a tap on a line opens a bottom sheet "Hata do / Quantity badlo" (Release 2).
- Removed lines stay for 3 seconds with a strike-through, then go. Changed quantities flash once and show the old value in grey: "3 kg > 2.5 kg".
- Agent: "Likh liya: valve, sensor, teen kilo gas." (no question). Correction: "Theek hai, valve hata diya." Telugu-English correction: "Gas dhai kilo." (the normaliser result is spoken back so the technician hears the number the system took).

**State 4. A choice is needed (source)**

```
+--------------------------+
| < Sunrise  VRF-02    [=] |
| (!) Ek sawaal            |
|                          |
|  Pressure sensor kahan   |
|  se lena hai?            |
|                          |
|  +--------------------+  |
|  | DEPOT (Madhapur)   |  |
|  | 1 hai, abhi        |  |
|  +--------------------+  |
|  +--------------------+  |
|  | MANGWAO            |  |
|  | 2 din lagenge      |  |
|  +--------------------+  |
|  Ya bolo: "depot"        |
+--------------------------+
```

- Two big options, each 88 px high. The default is the first and has a thicker border. The agent says: "Sensor depot se? Madhapur mein ek hai." The technician says "haan" or "depot" or taps.
- Tap on a choice needs the voice socket to carry a typed answer (Release 2, needs a contract change, section 12 of the plan). Release 1 keeps this voice-only and shows the question and options on screen.
- The gas source is not asked. It shows in the basket as "Van se".

**State 5. Waiting for the manager**

```
+--------------------------+
| < Sunrise  VRF-02    [=] |
| (o) Priya ko bheja       |
|                          |
|        ( clock )         |
|   Priya dekh rahi hai    |
|        0:42              |
|                          |
|  Sensor 19 din pehle     |
|  badla tha.              |
|  Gas 8,000 ka hai.       |
|                          |
|  Aane par main bataunga. |
|  Aap dusra kaam kar lo.  |
|  +--------------------+  |
|  | Yaad dilao   (Rel.2)|  |
|  +--------------------+  |
+--------------------------+
```

- No microphone needed. If the technician speaks, the agent still hears (a correction supersedes the approval, State 5b).
- The elapsed time is shown, the manager's first name is shown, and a vibration plus a rising two-note chime plays when the manager answers, even with the screen dim (screen stays on, wake lock).
- The wait text uses the first reason from the server findings, in the user's language, in the same 12 word limit. The server finding codes (`REPEAT_REPAIR`, `TECH_CAP_EXCEEDED`) map to fixed copy on the client; no free text from the model on the screen.
- After 2 minutes: "Abhi tak jawab nahi aaya", with a "Yaad dilao" button (needs a Core notification route, Release 3). The voice session must not close while waiting (fix `IDLE_TIMEOUT_S` behaviour, P0-4).

**State 5b. Correction after approval**

```
+--------------------------+
| (!) Manzoori badal gayi  |
|                          |
|  Gas 2.5 kg > 2 kg       |
|  Pehle wali manzoori     |
|  ab nahi chalegi.        |
|  Nayi bhej di.           |
|        0:00              |
+--------------------------+
```

- A strike-through "Manzoori mili" tag on the old state, an amber banner, a short vibration. Agent: "Do kilo gas. Pehle wali manzoori ab nahi chalegi, nayi bhej di."

**State 6. Decide: the read-back (the confirm screen)**

```
+--------------------------+
| (o) Priya ne haan kaha   |
|                          |
|  Suno aur dekho:         |
|                          |
|  1  Pressure sensor      |
|     covered, Madhapur    |
|  2 kg  Gas               |
|     aap charge: 6,400    |
|     Van se               |
|                          |
|  "Repair abhi baaki hai" |
|                          |
|  Bolo: "HAAN CONFIRM"    |
|        ( 27s )           |
|  +--------------------+  |
|  |   CONFIRM  (green) |  |
|  +--------------------+  |
|  [ Badlo ]  [ Phir sunao]|
+--------------------------+
```

- The whole screen is this one decision. The confirm button is full width, 72 px, green, and the only green thing. "Badlo" and "Phir sunao" are 56 px, side by side, grey, at least 12 px apart, and not adjacent to Confirm (24 px gap). Confirm is never directly above or next to a destructive control.
- While the read-back is playing the button is green but outlined and a caption says "Sun lo, phir confirm". The tap is accepted from the first moment (as today, the tap path exists for exactly this), the voice window arms after playback ends (unchanged). When the window arms, the phrase chip "Bolo: HAAN CONFIRM" lights up with a 30 s ring. The ring follows `confirmation.expires_at`; the button stays usable as long as the server accepts it.
- "Phir sunao" asks the server for a new read-back (needs a new client message, Release 2). "Badlo" closes the window and goes back to State 3 with the mic on.
- Agent (spoken, about 20 words): "Ek pressure sensor, covered, depot se. Do kilo gas, chhe hazaar chaar sau rupaye, van se. Repair baaki hai. Haan confirm bolo." The text is generated by the server (`readback.py`). The rewrite must keep the critical fields (part names, quantities, amounts) so `readback_matches` still arms the window.
- The version and hash are not shown. The confirm call still carries them (`ReadbackCard.confirm` already sends `version` and `hash`).

**State 7. Saved**

```
+--------------------------+
|                          |
|        ( tick )          |
|      Ho gaya!            |
|                          |
|  Sensor: Madhapur depot  |
|  se reserve              |
|  Gas 2 kg: van se        |
|  Aap charge: 6,400       |
|                          |
|  Repair abhi baaki hai   |
|                          |
|  +--------------------+  |
|  |  Gas cancel karo   |  |
|  +--------------------+  |
|  +--------------------+  |
|  |  Agla kaam         |  |
|  +--------------------+  |
+--------------------------+
```

- A tick, a double short vibration, a falling-rising "done" earcon. The receipt number is a small grey line under "Details" (collapsed). ERP sync status is one dot in the header: green once synced, grey while pending, amber with "Office ko dikha do" if failed (the authorisation is safe either way).
- "Gas cancel karo" is a convenience that starts the cancel flow with the mic open (it sends the same spoken-request path, so the server still writes the read-back and waits for a fresh confirm; needs the typed-input client message from Release 2). In Release 1 the technician says it, as today.

**State 8. Cancel read-back**

Same layout as State 6 with a red header "Cancel":

```
+--------------------------+
| (!) Cancel               |
|                          |
|  Cancel hoga:            |
|  2 kg  Gas  (van)        |
|  Customer ka 6,400 kam   |
|  Sensor rahega           |
|                          |
|  Bolo: "HAAN CONFIRM"    |
|  +--------------------+  |
|  |  CANCEL KARO (red) |  |
|  +--------------------+  |
|  [ Rehne do ]            |
+--------------------------+
```

- The button is red and says what it does ("Cancel karo"), not "Confirm version 1". The line shows "Customer ka 6,400 kam" (released value), not "Customer pays 6,400".
- Agent: "Do kilo gas cancel, sensor rahega. Haan confirm bolo." (about 10 words).

**State 9. Problems (always one screen, one button)**

| Problem | Screen | Button |
|---|---|---|
| No network | Top bar red: "Net nahi hai. Aapka kaam safe hai." Mic ring grey. | none, auto retries |
| Reconnecting | Amber: "Dobara jod raha hoon" | none |
| Voice failed twice | Confirm button stays; mic ring grey; "Awaaz nahi chal rahi. Button dabao." | Confirm (tap path) |
| Read-back expired | "Time khatam. Phir se sunaun?" | "Phir sunao" |
| Not understood | "Samajh nahi aaya" and the last heard text in small type | mic, "Phir bolo" |
| Manager said no | Red header "Manager ne mana kiya" plus the manager's short note | "Badlo" and "Chhod do" |
| Stock gone | "Sensor ab depot mein nahi hai" | the two source options |
| Cap or approval error from the server | one sentence, same wording on the manager screen | "Theek hai" |
| Session replaced (opened on another phone) | "Doosre phone pe khula hai" | "Yahan chalao" |

### 7.3 Target hero flow, fewest touches that is still safe

Signed in, microphone allowed.

| Step | Technician does | Screen state | Touches |
|---|---|---|---|
| 1 | Tap SHURU | 2 | 1 |
| 2 | Speaks the request | 3 | 0 |
| 3 | Interrupts: "Ruko, valve theek hai, sirf sensor" | 3 | 0 |
| 4 | Telugu-English: "Gas rendunnara kilo, three kaadu" | 3 | 0 |
| 5 | "Haan, depot se lo" to the one question | 4 then 5 | 0 |
| 6 | Waits, no touch | 5 | 0 |
| 7 | Chime. "Ruko, gas sirf do kilo chahiye" | 5b then 5 | 0 |
| 8 | Chime again. Read-back plays. Says "Haan confirm" | 6 then 7 | 0 |
| 9 | "Client ne gas mana kar diya, gas cancel karo" | 8 | 0 |
| 10 | "Haan confirm" | 7 | 0 |

One touch in total. Every confirmation is still a fresh, exact, server-checked utterance or a tap. No safety step is removed. The fallbacks (tap confirm, replay, hold to talk) are available on every state.

What cannot be removed: the manager wait (policy), the read-back (safety), the exact confirmation (safety), and the cancel read-back (spec 9.5).

### 7.4 Microphone modes

- Default: hands-free ("Always listening") with echo cancellation and noise suppression already on in `audioEngine.ts`.
- "Noisy place" switch in the menu turns on tap-to-talk and hold-to-talk on the one big bottom button. It is remembered per user in the profile (`/v1/me/preferences` already stores `language` and `phone`; a `mic_mode` value needs a small additive change, Release 2). Until then it is remembered in `localStorage`.
- Hold-to-talk stays as is (`ptt_start`/`ptt_stop`). Tap-to-talk (tap to start, tap again to send) needs no protocol change: it is two taps mapped to the same two messages. This helps a technician who cannot keep a thumb down while holding a tool.
- Auto suggestion: if three barge-ins in a minute are shorter than 400 ms, show "Bahut shor hai? Button dabake bolo" once. Threshold to tune from the noise programme in `design.md`.

### 7.5 Cues

| Moment | Sound | Vibration | Screen |
|---|---|---|---|
| Listening started | soft rising tick | 20 ms | ring starts |
| Heard something | none | none | basket updates |
| Manager answered (yes) | two rising notes | 2 short | green banner |
| Manager said no | one low note | 1 long (400 ms) | red banner |
| Read-back done, confirm now | one soft ping | 1 short | phrase chip lights, ring counts |
| Saved | rising-falling chime | 2 short | tick |
| Problem | low double note | 1 long | amber or red bar |
| 5 s left in window | soft tick every second | none | ring red |

Rules: sounds are short, below speech volume, never played over the agent's voice, and can be turned off in the menu. Vibration uses `navigator.vibrate` where supported (Chrome on Android; not Safari on iOS, so the screen cue must stand alone). Screen cues never depend on colour alone.

## 8. Error and recovery states (technician view)

Beyond the table in 7.2 State 9:

- **Misheard part.** The agent offers two named options, 2 to 6 words each: "Suction wala ya discharge wala?" The screen shows both as buttons (Release 2). The technician says "discharge" or taps. If neither is understood twice, show a part picker (search list of the asset's parts, large rows).
- **Quantity out of range** (`QTY_OUT_OF_RANGE`, `CLARIFY`). Agent: "Bees kilo? Zyada hai, dobara bolo." (spec 3.3 line, short enough). Screen shows the limit.
- **Interruption during read-back.** Window closes by design. Screen goes to State 3 with the mic open and a banner "Read-back ruk gaya", with "Phir sunao".
- **Stale draft.** The model gets `STALE_VERSION`. The screen already updates through the event stream. Spoken: nothing unless it changes the order; then one sentence.
- **Rejected approval.** Section 7.2, State 9.
- **Waiting too long.** At 2 minutes, a short "Abhi tak jawab nahi" line; at 5 minutes, "Priya ko call karo" (tel link from the manager profile phone; Release 3).
- **Dropped connection.** Reconnect with backoff 1, 2, 4, 8 s up to 30 s. Keep the basket (it is server state). On reconnect the server already sends "[system] Reconnected. Authoritative job context" (`socket.py` `new_live_session`); the agent says nothing unless a window was open. If a window was open, the screen says "Phir se sunao" and no old window is reused (this is the existing rule).
- **Sleep.** Hold a screen wake lock while a session is open (`navigator.wakeLock.request("screen")`). Release it on stop.
- **Background tab.** If the page goes to the background the session must say so on return: "Awaaz band thi. Shuru karo".

## 9. Login and first run

Today (S1): one card, a Google button (when configured) plus demo persona buttons labelled with ids. No language choice, no microphone check, no explanation of the phrase "haan confirm".

Proposed technician first run, three screens, about 40 seconds, done once:

1. **Welcome.** "Namaste Ravi" (name from the account), language buttons in their own script, 72 px: हिन्दी + English, తెలుగు + English, English. Sets `language` through `/v1/me/preferences`. One tap.
2. **Microphone.** A picture of a phone with a mic, one sentence, and a button "Mic chalu karo" which triggers the browser prompt. If refused: a screen with the 3 steps to allow it and a "Phir koshish karo" button. Never leave the user at "Microphone permission was refused. Allow it in the browser and try again." alone.
3. **Practice.** "Bolo: valve badalna hai". The screen shows a fake basket line ("1 Valve"), then "Ab bolo: haan confirm", the chip lights, and the technician says it once. This teaches the only phrase that matters. It uses a client-only practice mode with no server call. Skip is allowed.

Login itself:

- Keep Google sign-in for invited accounts (decided in `HANDOVER.md`). Make the button the only large thing on the page, and put the invited email, when known from the link (`?email=`), on the button: "Ravi ke Google se aao".
- Keep the session long. The refresh cookie rotates already; set the technician refresh lifetime to 30 days so the technician sees login about once a month (verify the current value in `services/core/workflows/auth.py`; this document does not assume it).
- Demo personas move behind a "Demo" fold on non-production hosts, and display names only (no ids, no language codes).
- Install prompt after the second successful job: "Home screen pe rakho". Needs a manifest and icon (Release 2).
- A technician with no jobs sees: "Abhi koi kaam nahi. Office se pooch lo." plus a call button to the ops number (needs a config value; Release 3).

## 10. Copy deck

Hinglish (hi-en) and Telugu-English (te-en) are romanised. Every line in these two columns is a proposal for native review. Mark: [REVIEW] on every Hindi and Telugu wording. I am not a native speaker of either; the register (formal or casual), the verbs for "reserve", "cancel", "manager" and the Telugu word order must be reviewed by a technician-level native speaker, not a translator. Part names and "confirm", "cancel", "manager", "depot", "van" stay in English because technicians say them that way (confirm with real recordings).

### 10.1 Screen text

| Key | English | Hinglish [REVIEW] | Telugu-English [REVIEW] |
|---|---|---|---|
| app greeting | Hello {name} | Namaste {name} | Namaskaram {name} |
| home title | Today's jobs | Aaj ka kaam | Ee roju pani |
| other jobs | Other jobs ({n}) | Doosre kaam ({n}) | Inka panulu ({n}) |
| past jobs | Past jobs | Purane kaam | Gatha panulu |
| start | START | SHURU | START CHEYYI |
| stop | STOP | ROKO | AAPU |
| hold to talk | HOLD AND SPEAK | DABAKE BOLO | NOKKI PETTI CHEPPU |
| ready | Speak | Boliye | Cheppandi |
| example | "Change the valve" | "Valve badalna hai" | "Valve maarchali" |
| connected | Connected | Judi hui hai | Connect ayyindi |
| writing | Writing it down | Likh raha hoon | Raastunnanu |
| wrong? | Wrong? Say it or tap. | Galat? Bol do ya dabao. | Tappa? Cheppandi leda nokkandi. |
| covered | covered | covered | covered |
| you charge | Customer pays {amt} | Customer ka {amt} | Customer ki {amt} |
| from van | from van | van se | van nundi |
| from depot | from {name} depot | {name} depot se | {name} depot nundi |
| question title | One question | Ek sawaal | Oka prashna |
| source question | Where to get the pressure sensor? | Pressure sensor kahan se lena hai? | Pressure sensor ekkada nundi teesukovali? |
| depot option | Depot, {n} in stock | Depot, {n} hai | Depot, {n} undi |
| order option | Order it, {n} days | Mangwao, {n} din | Order cheyyi, {n} rojulu |
| or say | Or say: "depot" | Ya bolo: "depot" | Leda cheppandi: "depot" |
| sent to manager | Sent to {name} | {name} ko bheja | {name} ki pampanu |
| waiting | {name} is looking | {name} dekh rahi hain | {name} chustunnaru |
| tell you | I will tell you when she answers | Jawab aane par main bataunga | Jawabu raagane nenu chebutanu |
| elapsed | {m}:{s} | {m}:{s} | {m}:{s} |
| remind | Remind | Yaad dilao | Gurtu cheyyi |
| manager said yes | {name} said yes | {name} ne haan kaha | {name} avunu annaru |
| manager said no | {name} said no | {name} ne mana kiya | {name} vaddu annaru |
| approval changed | Approval changed | Manzoori badal gayi | Anumathi maarindi |
| old approval void | The old approval no longer counts. A new one was sent. | Pehle wali manzoori ab nahi chalegi. Nayi bhej di. | Mundu anumathi ippudu chellu. Kotta di pampanu. |
| listen and look | Listen and look | Suno aur dekho | Vinandi, chudandi |
| say phrase | Say: "HAAN CONFIRM" | Bolo: "HAAN CONFIRM" | Cheppandi: "AVUNU CONFIRM" |
| confirm button | CONFIRM | CONFIRM | CONFIRM |
| change | Change | Badlo | Maarchu |
| hear again | Hear again | Phir sunao | Malli vinu |
| repair not done | The repair is not finished yet | Repair abhi baaki hai | Repair inka ayipoledu |
| saved | Done! | Ho gaya! | Ayipoyindi! |
| cancel title | Cancel | Cancel | Cancel |
| cancel line | Customer's {amt} comes off | Customer ka {amt} kam | Customer {amt} thaggutundi |
| part stays | {part} stays | {part} rahega | {part} untundi |
| cancel button | CANCEL | CANCEL KARO | CANCEL CHEYYI |
| leave it | Leave it | Rehne do | Vaddu |
| no network | No network. Your work is safe. | Net nahi hai. Aapka kaam safe hai. | Net ledu. Mee pani safe. |
| reconnecting | Reconnecting | Dobara jod raha hoon | Malli connect avuthunnanu |
| voice failed | Voice is not working. Press the button. | Awaaz nahi chal rahi. Button dabao. | Voice panicheyyadam ledu. Button nokkandi. |
| expired | Time is up. Hear it again? | Time khatam. Phir sunaun? | Time ayipoyindi. Malli vinipinchana? |
| not understood | I did not understand | Samajh nahi aaya | Ardham kaaledu |
| session elsewhere | Open on another phone | Doosre phone pe khula hai | Inko phone lo open undi |
| no jobs | No job now. Ask the office. | Abhi koi kaam nahi. Office se pooch lo. | Ippudu pani ledu. Office ni adagandi. |
| sync ok | Office updated | Office mein chadh gaya | Office lo update ayyindi |
| sync late | Office update is late. Your work is saved. | Office mein late hai. Aapka kaam safe hai. | Office update late. Mee pani save ayyindi. |

### 10.2 Spoken lines (agent)

| Moment | English | Hinglish [REVIEW] | Telugu-English [REVIEW] |
|---|---|---|---|
| first session | What do you want to change? | Boliye, kya badalna hai? | Cheppandi, emi maarchali? |
| noted | Noted: valve, sensor, 3 kilo gas. | Likh liya: valve, sensor, teen kilo gas. | Raasanu: valve, sensor, moodu kilo gas. |
| removed | OK, valve removed. | Theek hai, valve hata diya. | Sare, valve teesesanu. |
| quantity | Gas, two and a half kilo. | Gas dhai kilo. | Gas rendunnara kilo. |
| source question | Sensor from the depot? One at Madhapur. | Sensor depot se? Madhapur mein ek hai. | Sensor depot nundi? Madhapur lo okati undi. |
| need manager | Needs the manager's OK. | Manager ki manzoori chahiye. | Manager anumathi kavali. |
| sent | Sent to the manager. | Manager ko bhej diya. | Manager ki pampanu. |
| manager yes | Priya said yes. | Priya ne haan kaha. | Priya avunu annaru. |
| manager no | Priya said no. She wrote: {note}. | Priya ne mana kiya. Unhone likha: {note}. | Priya vaddu annaru. Vaaru raasaru: {note}. |
| correction after approval | Two kilo gas. The old approval is void. A new one is sent. | Do kilo gas. Pehle wali manzoori ab nahi chalegi, nayi bhej di. | Rendu kilo gas. Mundu anumathi chellu, kotta di pampanu. |
| read-back (repair) | One pressure sensor, covered, from the depot. Two kilo gas, six thousand four hundred rupees, from the van. The repair is not finished. Say "haan confirm". | Ek pressure sensor, covered, depot se. Do kilo gas, chhe hazaar chaar sau rupaye, van se. Repair baaki hai. "Haan confirm" bolo. | Oka pressure sensor, covered, depot nundi. Rendu kilo gas, aaru vandala naalugu vandala rupayalu, van nundi. Repair inka ayipoledu. "Avunu confirm" cheppandi. |
| saved | Done. Sensor and gas are reserved. The repair is not finished. | Ho gaya. Sensor aur gas reserve hain. Repair abhi baaki hai. | Ayipoyindi. Sensor, gas reserve ayyayi. Repair inka ayipoledu. |
| cancel read-back | Cancel two kilo gas. The sensor stays. Say "haan confirm". | Do kilo gas cancel. Sensor rahega. "Haan confirm" bolo. | Rendu kilo gas cancel. Sensor untundi. "Avunu confirm" cheppandi. |
| cancel saved | Gas cancelled. Sensor stays. Estimate is zero. | Gas cancel ho gaya. Sensor rahega. Estimate zero hai. | Gas cancel ayyindi. Sensor untundi. Estimate zero. |
| not understood 1 | Say it again. | Phir se bolo. | Malli cheppandi. |
| not understood 2 | Slowly, one part at a time. | Thoda dheere, ek ek part bolo. | Konchem melliga, okko part cheppandi. |
| not understood 3 | Press the button and speak. | Button dabake bolo. | Button nokki cheppandi. |
| near-confirm | Say "haan confirm", or press the green button. | "Haan confirm" bolo, ya hara button dabao. | "Avunu confirm" cheppandi, leda aakupachcha button nokkandi. |
| out of range | Twenty kilo? Too much. Say it again. | Bees kilo? Zyada hai, dobara bolo. | Iravai kilo? Ekkuva, malli cheppandi. |
| connection back | I am back. | Wapas aa gaya. | Malli vacchesanu. |

Note on the Telugu confirm phrase: the code accepts "avunu confirm" and "haan confirm" in both languages (`CONFIRM_PHRASES`). Telugu technicians may say "haan" or "avunu"; the chip should show the one the user's language uses.

Note on numbers: the read-back above writes amounts as words. The current server text writes "₹6,400" and `canonical_text` already strips "rupee", "rupaye" and "रुपये" and maps Hindi and Telugu number words (`understanding/numbers.py`) so the check should survive; this needs a test per language with audio replay (see plan item T-9).

### 10.3 Script versions for review (Devanagari and Telugu)

For the 10 most important lines. [REVIEW] all.

| Key | Devanagari [REVIEW] | Telugu script [REVIEW] |
|---|---|---|
| start | शुरू | స్టార్ట్ చేయి |
| ready | बोलिए | చెప్పండి |
| sent to manager | मैनेजर को भेज दिया | మేనేజర్‌కి పంపాను |
| manager yes | प्रिया ने हाँ कहा | ప్రియ అవును అన్నారు |
| say phrase | बोलो: "हाँ कन्फर्म" | చెప్పండి: "అవును కన్ఫర్మ్" |
| hear again | फिर सुनाओ | మళ్లీ వినండి |
| saved | हो गया! | అయిపోయింది! |
| repair not done | रिपेयर अभी बाकी है | రిపేర్ ఇంకా అయిపోలేదు |
| cancel button | कैंसल करो | క్యాన్సిల్ చేయి |
| no network | नेट नहीं है। आपका काम सेव है। | నెట్ లేదు. మీ పని సేవ్ అయింది. |

Both scripts are already in the accepted phrase list (`हाँ कन्फर्म`, `అవును కన్ఫర్మ్`), so showing them on the chip is consistent with what the server accepts.

## 11. Accessibility and performance requirements

Accessibility (technician surface):

- Targets: primary action 72 px high, full width; all other controls 56 px or more in both directions; at least 12 px between neighbouring targets; no control below 44 px anywhere (WCAG 2.5.5 AAA level). Test with real gloves; adjust.
- Placement: all primary and secondary actions in the lower 40 percent of the screen. Nothing the technician must touch within 56 px of the top edge except the menu.
- Contrast: 7:1 for body and primary text, 4.5:1 minimum for everything else, 3:1 for icons and borders. "Bright sun" mode: black on white, 2 px borders, no grey text.
- Text: 18 px minimum body, honour browser text size up to 200 percent without clipping, avoid text in images.
- Colour is never the only signal: icon plus word for every state. Green and red are not the only difference between Confirm and Cancel; the words differ and so does the position.
- Live regions: status changes (`role="status"` or `aria-live="polite"`) for state line and countdown (only the start and the 5 s warning, not every second), `role="alert"` for errors. Today only a few `role="status"` exist and nothing announces manager answers.
- Focus order follows reading order; every touch action also works from a keyboard or switch (already true for push to talk keys in `VoicePanel.tsx`).
- Motion: the ring animation respects `prefers-reduced-motion`. Haptics and sounds respect a menu switch.
- Language: `lang` attribute on `<html>` and on text blocks switches with the user language (`index.html` has `lang="en"` only). Use the Noto Sans Devanagari and Noto Sans Telugu fonts as the fallback; test line height for conjuncts.
- Time limits: the 30 s confirmation window stays (safety). Make it visible (ring and seconds) and offer "Phir sunao" at once on expiry (WCAG 2.2.1 timing; the server rule does not change).

Performance (budgets to hold, to be measured):

- First meaningful paint of the home state under 2 s on a mid Android phone on a slow 4G connection; the JS bundle for `/tech` under 150 kB gzip (measure `npm run build` first; I did not measure it).
- Start tap to "listening" under 1.5 s with permission already granted. `audioEngine.start()` prepares playback before `hello` (a rule in `voiceSession.ts`, keep it).
- Barge-in: playback flush on the device before the server is told (already so; keep). Measure the stop time at the speaker, target under 300 ms.
- Tap confirm to saved screen under 1.5 s on 4G.
- Reconnect within 5 s after the network returns; draft state restored without a new request from the technician.
- Work with SSE closed: the confirm button stays usable if the draft was last seen fresh within the window (today `connected` must be true, `ReadbackCard.tsx`); show "Net kamzor hai" and let the server decide, because the server rejects stale calls anyway. This is a judgement call for the owner: the server is the safety net, the client check is only convenience.
- Offline behaviour: the app shell is cached (service worker, Release 2) so the page opens without network and says so; no draft changes happen offline; nothing is queued offline because every change needs the server's fences.
- Low power: wake lock only while a session is open; release on background; no continuous animation after 30 s of silence.

## 12. Measurement plan for real technicians

Aim: find out whether the redesign cuts touches and errors without raising mis-confirmations. Run the current build first as a baseline, then Release 1 of the redesign.

Participants: 8 technicians per language (hi-en, te-en) is a pilot; at least 5 per language gives a first signal for large problems (Nielsen's often quoted 5 users find most large problems; treat it as a rule of thumb, not a statistic for this app). Include 2 who rarely use apps. Compensate time, and obtain consent for recording (the spec already limits voice retention to consented eval sets, spec 10.3).

Conditions: (1) quiet room with headset, (2) plant room or a recorded plant-room noise played at a measured level near the phone (use the noise programme levels in `design.md`), (3) with work gloves, (4) in outdoor glare. One technician does conditions 2 to 4 with the same task order shuffled.

Tasks (each with a fixed script card, in the technician's own words allowed):

1. Start and give the repair request (valve, sensor, gas 3 kg).
2. Correct a part and a quantity.
3. Choose a source.
4. Wait for the manager (an ops colleague answers at a random 30 to 180 s).
5. Correct a quantity after approval.
6. Hear the read-back and confirm by voice.
7. Repeat 6 with a forced voice failure and confirm by tap.
8. Cancel the gas and confirm.
9. Recover from: dropped network for 20 s, a stale approval, an expired read-back, an unclear word.

Record per task: success without help (yes or no), time from task card to done, taps, holds, scrolls, spoken turns, number of times the agent was interrupted, number of "not understood", number of wrong confirmations (must be zero), whether the participant looked at the screen before confirming (eye gaze by observer), self-rated difficulty (1 to 5, with a picture scale), and the exact words used to confirm.

Task success targets for Release 1 (starting points, not verified numbers): 90 percent success without help on tasks 1 to 6 in quiet; 80 percent in noise; zero confirmations of an old or wrong draft; median hero time under 3 minutes; median taps plus scrolls under 3.

Instrumentation (add client events, Web owner): tap, scroll distance, state entered, time in state, voice mode, read-back played, window armed, confirm by voice or tap, window expired, replay pressed. No audio kept unless consented. Reuse the Ops trace for the server side. Send events through an existing logging path; do not add a third-party SDK.

Debrief questions: What did the agent say that you did not need? What did you not understand on the screen? When did you not know what to do next? Which button did you miss with gloves?

Decision rule: any wrong confirmation, any commit of a draft the participant did not intend, or any participant unable to confirm in noise by either path is a stop and fix.

## 13. Risks

- **Shorter read-back vs the verifier.** The server only arms the window if the spoken transcript contains every critical field (`readback_matches`). A shorter text still contains them, but number words ("chhe hazaar chaar sau") must normalise to 6400. Test by audio replay in both languages. A bad rewrite makes the window fail and push users to tap. Mitigation: keep `critical` unchanged and add tests per language before shipping.
- **Telugu and Hindi wording.** The copy is unreviewed. A wrong register (too formal, or a word that sounds rude) loses trust. Mitigation: native review, then a 5 person read-aloud check.
- **Defaulting the gas source.** It moves a decision from the technician to the server. Mitigation: only when exactly one non-procurement source can supply the full quantity, always shown on screen and spoken in the read-back, and the technician can change it ("gas depot se"); never default a procurement source; the default is part of the draft hash like any other source.
- **Tap choices and replay buttons need protocol changes.** They go into the voice socket or new tool-backed routes. AGENTS.md says a draft change goes through a tool, never a free-form REST write, so these must reuse the model tool path or a server function with the same fences. They need change requests (`docs/change-requests.md`) and the owner's approval for frozen files (`docs/api.md` lists the WS control messages).
- **Auto-reconnect safety.** A reconnect must never reuse an old confirmation window. The server already creates a new session id and closes old windows; keep that rule and test it with the replaced-session tests in `tests/voice`.
- **Pinned Confirm button.** More reachable means easier to tap by accident. Mitigation: it is enabled only when the server window is open and bound to the shown draft; keep a 24 px gap to other buttons; the server checks version and hash anyway; add a 300 ms press-and-hold feel only if testing shows accidental taps (not by default, because holding is hard with gloves).
- **Haptics and sound** are unreliable on iOS Safari and in loud plants. They are extra cues, never the only one.
- **Idle timeout and wait.** If the voice session closes while waiting for approval, the agent cannot speak the result. Needs a live test before the plan's fix is designed.
- **Screenshots and counts are from a scripted walk without live audio.** Treat agent speech counts as estimates until a live run.
- **Scope creep.** The prototype shows more states than Release 1 builds. The plan marks what is Release 1.
