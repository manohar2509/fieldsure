# UX implementation plan

Date: 4 Dec 2026. Source: `technician-ux-review.md` and `manager-and-ops-ux.md`. Status on 4 Dec 2026: Release 1 is built and merged except T-8 and T-9, which wait for the owner (see `HANDOVER.md`). Release 2 is not started. Each item says which files change, whether it touches a frozen interface (listed in `AGENTS.md`: `schema.sql`, `contracts.py`, `events.py`, `erp/base.py`, `docs/api.md`), effort (S under a day, M one to three days, L more), risk, and how to test it.

Ownership follows `AGENTS.md`: Web and evidence owns `apps/web`; Voice owns `services/core/voice` and `understanding`; Core owns `domain`, `workflows`, `app`. A change in another owner's folder needs that owner, and anything frozen needs an entry in `docs/change-requests.md` first. Merge order is core, voice, worker, web.

Rule for all items: do not weaken an existing test. Where a string in a web test changes because the screen wording changes, update the test with the new wording and keep the behaviour it checks.

## Release 1: technician fixes that matter most

Goal: cut the scrolling and the confusion, with no contract change and no change to a safety rule. Expected result on the hero job: touches from about 9 to 1 on the happy path, about 15 to 3 on the tap path.

### T-1. One-screen job view with a pinned action bar (Web), effort M, risk medium

- Files: `apps/web/src/screens/Tech.tsx`, `apps/web/src/components/VoicePanel.tsx`, `ReadbackCard.tsx`, `DraftCard.tsx`, `ReceiptPanel.tsx`, `ReservationCard.tsx`, new `apps/web/src/components/tech/` (state header, basket, action bar), `apps/web/src/styles.css`, tests `Tech.test.tsx`, `ReadbackCard.test.tsx`, `ReceiptPanel.test.tsx`.
- Change: replace the vertical stack with the states in review section 7 (home, listening, basket, waiting, decide, saved, cancel, problems). The state comes from `draft.phase`, `draft.kind`, `confirmation.state` and the voice state, all already available. The action bar is `position: sticky; bottom: 0` with the safe area inset. Draft details, receipt number, ERP state and reservation balances move into a collapsed "Details" sheet.
- Frozen: no. No API change.
- Test: component tests per state (draft phase to screen); a layout test at 375x812 that asserts no vertical scroll in the main flow and that the confirm button is inside the bottom 40 percent (use bounding boxes in a browser test; jsdom has no layout, so add this to a Playwright smoke or a manual checklist and say so). Keep the existing behaviour tests for `ReadbackCard` (stale, expired, consumed, error codes).
- Done when: the hero job in the fake stack never needs a scroll to see the basket, the read-back or the confirm button.

### T-2. Plain wording and number format (Web), effort S, risk low

- Files: `apps/web/src/core/draftModel.ts` (`PHASE_LABEL`, coverage labels), `core/money.ts` (add a display helper without paise when whole, never used for logic), new `core/units.ts` (g to kg display, display only), `DraftCard.tsx`, `ReadbackCard.tsx`, `JobList.tsx`, `Tech.tsx`, tests `draftModel.test.ts`, `money.test.ts`.
- Change: remove "Version n · hash" and ids from the technician view; warehouse ids become names ("Van", "Madhapur depot": data already in `JobContext.stock` and `warehouses`); "3000 g" to "3 kg"; "₹9,600.00" to "₹9,600"; cancellation lines say "Customer ka 6,400 kam" and the column header is not "Customer pays"; button "Confirm" and "Cancel", not "Confirm version n". The confirm call still sends `version` and `hash` unchanged.
- Frozen: no. Money stays integer paise; only formatting changes. Keep the existing rule that money is never computed on the client.
- Test: unit tests for the display helpers (positive and negative: 999 g, 1000 g, 2500 g, 0, non-whole rupees keep paise); a test that the confirm request body still contains `version` and `hash`.

### T-3. Home, start and mic mode (Web), effort M, risk medium

- Files: `Tech.tsx`, `JobList.tsx`, `VoicePanel.tsx`, `voice/voiceState.ts` (`micLabel` into language-aware copy), new `apps/web/src/core/copy.ts` (a small string table for en, hi-en, te-en, keyed as in review section 10), tests `voiceState.test.ts`, `Tech.test.tsx`.
- Change: show only open jobs on home, past jobs in a fold; if exactly one open job, show one big card and a full width Start; if several, a card each and no auto-select. Language select moves to a menu sheet. Mic mode: remove the radios, add "Noisy place" in the menu (stored in `localStorage` in Release 1, in the profile in Release 2), and map tap-to-talk (tap to start, tap to send) to the existing `ptt_start`/`ptt_stop` messages, with hold still working. No protocol change.
- Frozen: no.
- Test: jobs filter and ordering tests (open first; none open; two open); tap-to-talk sends one `ptt_start` and one `ptt_stop` (extend `voiceSession.test.ts`); hold still works; menu setting persists.

### T-4. Confirm clarity (Web), effort S to M, risk medium

- Files: `ReadbackCard.tsx`, new `ConfirmRing` component, `VoicePanel.tsx`, `styles.css`, `ReadbackCard.test.tsx`.
- Change: show the phrase chip ("Bolo: HAAN CONFIRM", in the user's language and script) the whole time the window is open, light it when `confirmation.state === "armed"`; show the countdown from `expires_at`; the button stays full width and pinned. Replace the dead end text "This confirmation is closed or expired. Request a fresh read-back." with "Time khatam. Bolo: phir sunao" until T-14 adds a button. Keep every guard: `ready`, `matches` of version and hash, `consumed`, `invalid`, `connected`, `busy`.
- Frozen: no.
- Test: existing guard tests stay green; add: chip visible while opened or armed, hidden when closed; countdown reaches zero and disables the button; stale hash still disables.
- Safety check: confirm the button is never enabled for a window whose version or hash differs from the draft shown (the current `matches` test must remain).

### T-5. Cues: haptics, earcons, wake lock (Web), effort S to M, risk low

- Files: new `apps/web/src/core/cues.ts` (vibration and short synthesized tones with Web Audio, no audio files to commit), hooks in `Tech.tsx` on phase and event changes, `VoicePanel.tsx` for the wake lock, `useReloadTick` or `hooks.ts` for events, tests `cues.test.ts`.
- Change: cues from the table in review section 7.5; `navigator.wakeLock` while a session is open; menu switch for sound and vibration; all guarded by feature detection (iOS Safari has no `vibrate`; screen cues must stand alone).
- Frozen: no.
- Test: cue mapping unit tests with a fake `navigator.vibrate` and a fake `AudioContext`; wake lock acquired on open, released on stop and on `visibilitychange`; no cue plays while the model is speaking.

### T-6. Reconnect and no idle close while waiting (Web and Voice), effort M, risk medium to high

- Files: `apps/web/src/voice/voiceSession.ts`, `VoicePanel.tsx`, `voiceState.ts`; Voice: `services/core/voice/reducer.py` (`IDLE_TIMEOUT_S`, `_idle_timeout`), `tests/voice/test_reducer_*`.
- Change: Web auto reconnect with backoff 1, 2, 4, 8, up to 30 s while the page is visible, keeping the same job; show "Dobara jod raha hoon". Voice: the idle timer does not run while the phase is `AWAITING_APPROVAL` (or an approval is pending), so the session survives a manager wait; first confirm the real behaviour with a live run (review P0-4 is "to verify live").
- Frozen: no, if no new message is added. The existing renewal rule (never renew while reading back, waiting for confirmation or committing) stays.
- Test: reducer test that idle does not close during `AWAITING_APPROVAL` and does close in `DRAFTING` after 120 s (negative test); web test for reconnect with a fake socket (success after 2 tries, give up after the cap and show one Start button); a test that a reconnect never reuses an old window (the replaced-session tests in `tests/voice/test_m2_ports_pg.py` must stay green).

### T-7. Agent speech rules (Voice), effort S, risk low to medium

- Files: `services/core/voice/prompt.py`, tests `tests/voice/` (prompt content test), eval cases in `eval/`.
- Change: add the rules of review section 6.4 in a compact form (12 words per sentence, 2 facts per sentence, no echo of the draft, no ids or amounts outside the read-back, one acknowledgement after each change, silent while the manager decides, one sentence for a voided approval, two-step "not understood" recovery, near-confirm hint). Keep the prompt short because context is re-billed every turn (spec 10.1): target under 40 extra tokens per rule, 300 in all.
- Frozen: no.
- Test: a prompt-contains test for each rule (cheap), and an eval run of the hero script on live Gemini recording speech units, words per sentence, and turn count. Do not spend on live calls without the owner. Record results in `docs/runbook.md`.
- Risk: prompt changes shift model behaviour; keep the "[system]" handling and the "speak read-back exactly" rule untouched.

### T-8. Default the only sufficient non-procurement source (Core), effort M, risk medium

- Files: `services/core/workflows/drafts.py` and/or `validation.py` (snapshot of sources), `services/core/workflows/options.py` unchanged, tests under `tests/integrity/` (real Postgres) and `tests/unit/`.
- Change: when a patch adds a line with no `warehouse_id`, and exactly one non-procurement source holds enough available stock for the full quantity, set that source and record it in the draft like any chosen source. If none or more than one, behave as today (R07 asks). Never default procurement. Re-evaluate on a quantity change: if the chosen source can no longer supply it, clear the source so R07 asks again.
- Frozen: no (uses `DraftLine.warehouse_id`, which exists). It changes the behaviour of R07 at spec section 8, so it needs the owner's approval as a rule change even if no file is frozen. Write the decision in `docs/` first.
- Test: positive (gas with only the van having stock gets V-17, same version count as an explicit choice, hash includes the source); negative (two sources with stock leaves it unset; none with stock leaves it unset and R07 blocks; procurement never auto chosen; quantity raised above the van stock clears the default); concurrency (two sessions drafting against the last unit still see the existing stock race behaviour, T09 stays green).
- Done when: the hero flow needs no gas source turn and the draft shows "Van se".

### T-9. Shorter, single-language read-back (Core, with Voice tests), effort M, risk high

- Files: `services/core/domain/readback.py` (templates for `en`, `hi-en`, `te-en`, and the cancellation and completion builders), `services/core/understanding/phrases.py` (only if a new number or currency word needs mapping, not the confirm list), tests `tests/unit/test_m2_rules_readback.py`, `tests/voice/test_reducer_confirmation.py`, audio replay cases in `eval/`.
- Change: about 20 words, no English connectors inside Hindi or Telugu sentences, numbers written as words in the target language, same facts: operation, each line with name, quantity, coverage, source, total, and the "not finished" note and the confirm phrase. `critical` fields must stay equivalent so `readback_matches` still arms the window only when every part name, quantity and amount was spoken.
- Frozen: no (`readback.py` is not on the list). Wording needs native review first (review section 10 is a proposal).
- Test: every language keeps every critical field in the text; the matcher accepts the spoken form ("chhe hazaar chaar sau" matches 6400, "do kilo" matches 2 kg, Telugu forms); negative tests: a wrong quantity or a missing part name does not arm; a transcript missing the amount does not arm. Then an audio replay with real TTS output before shipping, per the Voice owner's harness.
- Risk: if the shorter text drops a critical field the window never arms and everyone falls back to tap. Ship behind a language flag, hi-en first.

### T-10. Targets, contrast, language attribute (Web), effort S, risk low

- Files: `apps/web/src/styles.css`, `apps/web/index.html`, `components/LoginView.tsx`, tests `App.test.tsx`.
- Change: `button` min height 56 px (72 px for the primary action), spacing rules for adjacent buttons (12 px, 24 px next to Confirm), body 18 px, 7:1 text colour tokens, `prefers-reduced-motion`, a "Bright sun" class, `lang` attribute switching with the user language, `<meta name="theme-color">`, `viewport-fit=cover`.
- Frozen: no.
- Test: a jest-axe or axe run in the existing test setup if allowed by the dependency rules (adding a dev dependency needs the owner); otherwise a Playwright check of computed sizes; manual contrast check with a tool.

### T-11. Waiting for manager and approval changes (Web), effort S, risk low

- Files: `Tech.tsx`, new waiting component, `core/draftModel.ts` (finding code to copy map: `REPEAT_REPAIR`, `TECH_CAP_EXCEEDED`, `CLIENT_CAP_EXCEEDED`), tests.
- Change: States 5 and 5b of the review. Map server finding codes to fixed localized copy on the client; do not show model text. Elapsed timer from the time of the request (use the draft's phase change time; if not available in `DraftView`, use the client clock from when the phase changed and say so; a server timestamp would be an additive API field and needs a CR).
- Frozen: no for the client-only timer.
- Test: phase to screen mapping; the correction after approval shows the voided approval and the new request.

### T-12. First run and login polish (Web), effort M, risk low

- Files: `LoginView.tsx`, new `FirstRun.tsx`, `App.tsx`, `core/auth.ts`, tests `App.test.tsx`.
- Change: review section 9: language, mic permission with a recovery screen, a practice step for "haan confirm" (client-only), demo personas folded and labelled by name, empty state for no jobs. Preference stored through the existing `POST /v1/me/preferences`.
- Frozen: no.
- Test: first run shown once (stored flag), refusal path shows steps and retry, language persists, a user with no jobs sees the empty state.
- Also check, not change: the refresh cookie lifetime for technicians (`services/core/workflows/auth.py`) to see how often a technician logs in.

### M-1. Manager card on a phone (Web), effort S to M, risk low

- Files: `apps/web/src/screens/Manager.tsx`, `styles.css`, `Manager.test.tsx`.
- Change: fix the 411 px overflow (`min-width: 0`, a stacked line layout instead of a table below 30 rem); decision first order (who, why, what, how much, buttons); Approve green and full width, Reject a secondary button with its own row and a 24 px gap; remove "Refresh requests"; superseded cards drop the "Approved" text and show "Ravi ne badal diya. Naya dekho." with a button to the new request; cap bar.
- Frozen: no.
- Test: the existing stale tests (STALE_VERSION, APPROVAL_MISMATCH, disabled controls) stay; add: a superseded card has no enabled action and no "Approved" text; layout check that `scrollWidth <= clientWidth` at 375.

### M-2. Manager arrival cue (Web), effort S, risk low

- Files: `Manager.tsx`, `core/cues.ts` (from T-5), `index.html` title update hook.
- Change: sound, vibration, document title count and wake lock when a new pending item arrives.
- Frozen: no. Test: cue fires once per new `draft_id:version`, not on refresh of the same item.

### O-1. Ops story view, part one (Web), effort M, risk low

- Files: `apps/web/src/screens/Ops.tsx`, `core/trace.ts`, `OpsTeamPanel.tsx` split into a Team tab, tests `Ops.test.tsx`, `trace.test.ts`.
- Change: Live and Team tabs; plain-language event sentences with the raw name on hover; the stress checks renamed with a "what this tries" line and a result sentence; "Reset demo" behind a confirm; team invite with labelled fields and an outcome panel; assign button on a job row.
- Frozen: no.
- Test: event to sentence mapping for every event name in `events.py` (the existing vocab test that compares names must stay green), confirm sheet on reset, invite outcome states.

## Release 2: needs a protocol or contract change, or is larger

### T-13. Tap choices and typed answers, effort L, risk high, FROZEN: yes (`docs/api.md` WS messages; possibly `contracts.py`)

- Why: choices (source, part) by tap are the biggest remaining touch and turn saver in noise, and "Gas cancel karo" as a button.
- How: a new client voice message that carries a typed utterance or a structured choice into the same session, so the model still calls the same tools under the same fences (a draft change never goes through a free-form REST write, `AGENTS.md` rule 3). Record in `docs/change-requests.md` and in `apps/web/dev/fake-voice-server.ts` and `src/voice/protocol.ts` together (web `AGENTS.md`).
- Files: `apps/web/src/voice/protocol.ts`, `voiceSession.ts`, `dev/fake-voice-server.ts`, `services/core/voice/socket.py`, `reducer.py`, `messages.py`, `docs/api.md`.
- Test: protocol parse tests; a stale choice (old version) returns `STALE_VERSION`; a typed choice cannot confirm or approve; unknown message ignored; reducer test that a typed utterance advances the turn fence like speech.

### T-14. "Phir sunao" (replay the read-back), effort M, risk medium, FROZEN: yes (WS message in `docs/api.md`)

- Message `request_readback` that injects the same system text the reducer already uses on a mismatch ("Call prepare_confirmation again and read its text") and opens a fresh window; the old window is closed first. Files as T-13 plus `reducer.py`.
- Test: a replay opens a new nonce and closes the old one; a confirm of the old nonce fails; replay is refused when the phase is not reading back or awaiting confirmation.

### T-15. Mic mode in the profile, effort S, risk low, FROZEN: no if additive in `technician_profiles`; yes if it needs `schema.sql`

- A new additive migration (no baseline rewrite, as in `M2-M3-HANDOFF.md`), `POST /v1/me/preferences` accepts `mic_mode`. Touches `docs/api.md` (frozen) because the body changes: needs a CR.

### T-16. Installable shell, offline page, reconnect banner, effort M, risk medium

- Files: `apps/web/index.html`, new `apps/web/public/manifest.webmanifest`, icons, service worker cached shell only (no API caching, nothing queued offline), `vite.config.ts`. Frozen: no. Test: offline load shows the shell and the "Net nahi hai" state; the service worker never caches `/v1/*`.

### T-17. Noise helper, effort M, risk medium

- `voice/voiceDetector.ts` thresholds from the noise programme, the "Bahut shor hai" suggestion, and instrumentation. Needs the noise measurements in `design.md` before tuning. Test: detector unit tests with recorded noise samples; barge-in tests stay.

### T-18. Client instrumentation for the measurement plan, effort M, risk low

- Events listed in review section 12 sent to a small Core endpoint or log. Any new route needs `docs/api.md` (frozen) and `tests/unit/test_routes_match_api_doc.py` to stay equal, so this is a CR.

### T-19. Editing from the basket (tap a line to remove or change quantity), effort L, risk high, FROZEN: yes

- Same path as T-13 (structured answer through the model path). Do not add a REST write.

### M-3. Structured reject reasons, effort M, risk medium, FROZEN: yes (`docs/api.md` approve body, `contracts.py` if the model-facing reply changes)

- Body field `reason` from a fixed list, carried into the `approval.decided` event data (already read by the reducer as `reason`). Test: invalid reason refused with 422; reason reaches the injected text.

### O-2. Judge-view data: history and before and after, effort L, risk medium, FROZEN: yes for any new route (`docs/api.md`)

- Events history on load, a draft-start stock snapshot, ERP panel. Check first whether the SSE resync already replays recent events (`onResync` in `Ops.tsx`). Test: reload shows the same timeline; the snapshot is taken once per draft and never updated.

### O-3. Latency badges from real telemetry, effort M, risk low

- Voice emits first-audio, barge-in stop and decision timings as telemetry events (behind the telemetry interface, `services/*/platform/gcp/`), Ops shows "not measured yet" when absent. Frozen: `events.py` if they become domain events; prefer telemetry to avoid that.

## Release 3: later

- Web push for managers and technicians (service worker, a platform adapter under `services/core/platform/`, config only through environment variables).
- "Yaad dilao" and "Priya ko call karo": a notification route and a phone link from the manager profile.
- "Poocho" (manager asks the technician a question).
- Timeout and escalation policy for approvals (a business decision first).
- Hindi and Telugu voice prompts native-reviewed and tuned from real recordings (design.md noise programme).
- Dark and high-contrast themes beyond "Bright sun".

## Suggested order

1. T-2, T-10 (cheap, no risk, visible at once).
2. T-1, T-3, T-4, T-11 (the screen).
3. T-5, M-1, M-2 (cues and manager).
4. T-7, T-8 (agent speech and the avoidable question; needs the owner's approval for T-8).
5. T-6 (after a live run confirms the idle behaviour).
6. T-9 (after native review and the audio replay harness).
7. T-12, O-1.
8. Release 2 items together as one protocol change request: T-13, T-14, T-15, T-18, M-3.

## Checks before each merge

`make lint`, `make test`, `make test-integrity` (for Core items), `make web-lint`, `make web-test`, `make web-build`. A change that alters a visible string updates its test in the same commit. Do not run `make deploy-staging` or `make promote`.
