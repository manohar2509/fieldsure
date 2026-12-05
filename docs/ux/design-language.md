# FieldSure design language (technician, manager, Ops)

> **Revision 2 (5 Dec 2026).** `benchmark-round2.md` replaces parts of this spec after owner feedback on the first page, motion, colour and font. It supersedes: the dark navy header and the blue palette in sections 2 and 7 (now Paper and Indigo with a light header, and Ink Night for the first page and Ops), the system font and bold headings in section 3 (now Inter, weight 500 for large text, tight tracking), and the all-fast motion tokens in section 5 (a slower arrival tier is added, with the rule that arrival is slow to look at and never slow to use). Content fade rules (section 6), components (section 4) and tasks 1 to 16 (section 10) stand. Tasks 17 to 23 are in the round 2 file.

Status: proposal from the `ui-benchmark` session, 5 Dec 2026. Evidence is in `benchmark-research.md`, gaps in `benchmark-gaps.md`, mockups in `mockups/`. It extends `design-system.md` (tokens, density, components); it does not replace it. Nothing here changes code. Where this document and `design-system.md` disagree, the owner decides; the intent is that the tokens stay and the shell, states and motion are added.

## 1. Principles

1. **One product, three densities.** The same shell, tokens, state colours and component names for every role. Only density changes: comfortable for the technician, compact for manager and Ops.
2. **State first.** The largest object on the technician screen is the live state. The largest object on the manager screen is the decision. The largest object on the Ops screen is the number of things that need a person.
3. **Show the work.** Every server step the user is waiting for appears as a line in an action timeline, with the server's own words. The model proposes, the server decides, and the screen shows which part is which.
4. **Explain, do not score.** Risk is shown as server findings in plain sentences. The browser never computes risk, money or approval (AGENTS.md rules 1 and 2).
5. **Decisions never fade.** A pending approval and a read-back stay on screen until the server ends them. Motion is only for state change, not decoration.
6. **Words before colour.** Every state has an icon, a word and a colour. Colour is never the only signal.

## 2. Shell

One header for all three roles, 52 px, brand deep blue (`--brand-deep` `#0e2a5c`, white text, contrast 13.96:1). It is the login screen's panel made thin.

| Zone | Technician | Manager | Ops |
|---|---|---|---|
| Left | Brand mark, back arrow on a job | Brand mark | Brand mark |
| Centre | Job title and equipment (one line, truncates with the full text in a title attribute) | Tab: Approvals | Tabs: Live, Dispatch, Team |
| Right | Live state dot and user menu | User menu and pending count | Live updates dot, user menu |
| Under the header | Live state band (section 4.1) | Queue summary line | Health strip (section 4.12) |
| Bottom | Action bar (primary action) | Action bar inside the approval sheet | none |

Rules:
- Width: phone width below 640 px. Technician at 640 px and above is a centred 480 px column on `--surface-3` with a visible 1 px edge and shadow, so it reads as a deliberate phone view. Manager is a two pane layout from 960 px. Ops uses the full width up to 1440 px.
- The header carries identity and navigation only. No actions except the user menu.
- A fixed bottom bar always reserves its height as bottom padding of the scroll area (this is the fix for the covered legend, `benchmark-gaps.md` rank 3).
- Brand shell is the same in light and bright-sun themes. Bright-sun only changes the content surface.

## 3. Type, space, shape

Keep the current tokens (`--fs-xs` 12 to `--fs-3xl` 32, 4 px space steps, radii 4, 6, 10). Role of each size:

| Role | Size | Weight | Use |
|---|---|---|---|
| Caption | 12 | 500 | Timeline times, chip text, table headers (uppercase 11 not used) |
| Label | 13 | 600 | Field labels, chip text on dense screens |
| Body | 15 (17 technician) | 400 | Sentences |
| Title | 20 | 600 | Card and sheet titles |
| Headline | 24 | 600 | Live state word, totals |
| Display | 32 | 600 | Countdown, read-back phrase on a phone |

Money, quantities and time use tabular numerals. Line length stays under 70 characters on 1280. One new token is proposed: `--fs-4xl: 2.5rem` for the read-back phrase and the manager total on a phone, only if the owner wants it larger than 32.

Target sizes (WCAG 2.2 SC 2.5.5 gives 44 px, SC 2.5.8 gives 24 px):

| Control | Technician | Manager | Ops |
|---|---|---|---|
| Primary action | 72 px | 56 px | 44 px |
| Decision buttons (approve, reject, confirm) | 72 px | 52 px and 48 px | 44 px |
| Any other tap target | 48 px | 44 px | 36 px, 24 px minimum |
| Gap between approve and reject | n/a | 24 px | 12 px |

## 4. Shared components

Each component has one name, one file under `apps/web/src/components/ui/`, and the same look in all roles.

### 4.1 Live state indicator (`LiveState`)

A band under the header on technician screens, a dot in the header on manager and Ops. States follow the voice reducer and the LiveKit pattern of one named state with boolean helpers (the component exposes `isListening`, `isBusy`, `isBlocked`, `isFinished`, so screens do not compare strings).

| State | Word (en) | Icon | Colour role | Motion | Sound |
|---|---|---|---|---|---|
| connecting | Connecting | spinner ring | muted | ring turns | none |
| idle (mic off) | Mic off | mic with slash | muted | none | none |
| listening | Listening | mic | `--accent` | level ring follows input volume | short tick on start |
| you are speaking | Hearing you | mic with bars | `--accent` filled | bars follow volume | none |
| thinking | Checking | three dots | amber (`--warn-text` on `--warn-bg`) | dots step, 1.2 s loop | none |
| speaking | Speaking | speaker | teal `#0b5d5d` | bars follow output | none |
| waiting for manager | Manager is looking | clock | amber | seconds counter, no loop | none |
| read-back | Say "haan confirm" | check in ring | `--go` | ring countdown | read-back tone |
| reconnecting | Reconnecting | ring broken | amber | ring turns | none |
| failed | Voice stopped | warning | `--stop` | none | low tone once |

Rules: the band is 64 px tall on a phone, 40 px when a read-back or approval card is open. State changes cross-fade the icon and word in 160 ms. Listening and speaking must be distinguishable with the sound off and the colours removed (icon, word and bar shape differ). A pulse never runs longer than the state itself, and there is no looping animation when reduced motion is on.

### 4.2 Action timeline (`ActionTimeline`)

A vertical list of server steps for the current turn. Each row: icon, sentence, time (caption, tabular), and a status (done, running, blocked, failed). Rows are appended, never rewritten.

Steps for the hero request (words from the server findings, not from the model):
1. Heard: "2 kg R410A and a pressure transducer" (shown as heard, with a pencil to correct it by voice)
2. Part found: "Pressure transducer PT-01" (part names stay in English)
3. Contract: "Covered by contract" or "Not covered"
4. Repeat repair: "This part was replaced recently" (amber)
5. Stock: "R410A on van V-17, 2 kg free"
6. Limits: "More than your limit of Rs 3,000"
7. Manager: "Sent to Priya, 0:12" then "Priya approved" with a clock
8. Read-back, Confirmed, Saved, "Sent to ERP" then "Synced"

Behaviour: the newest row enters with a 240 ms slide of 8 px and a fade; older rows collapse to one line after 10 s but stay in the list. The whole list is a `role="log"` with `aria-live="polite"`, so a screen reader hears each new step once. On the technician screen the timeline shows the last three rows with "All steps" opening a sheet. On Ops it is the main content (section 4.12). A blocked row (for example stock short) is never collapsed.

Data: the steps come from the draft view and findings the server already returns, plus the tool result events. If a "tool started" event is missing, ask for it through `docs/change-requests.md`; do not invent a client-side guess.

### 4.3 Approval sheet (`ApprovalSheet`)

Opens from the queue row. Bottom sheet below 640 px, centred dialog above. Built on the existing `Sheet`, with the Radix alert dialog behaviour: focus trap, Escape closes, focus returns to the row. It does not auto-focus Approve.

Order of content: who and which job and how old, "Why you" findings, "What" lines, total, limit meter, note, footer. The footer is sticky and always visible: Reject (48 px, red outline) at least 24 px from Approve (56 px, green fill), then one line "You approve exactly this order, v1 8f40cbf7. If it changes, the approval ends." The scroll area has bottom padding equal to the footer height.

If the draft changes while the sheet is open: the content cross-fades to the new version in 160 ms, a banner "This order changed. Your earlier view no longer counts." stays until the manager taps "See new", and Approve is disabled for 1 s after the swap so a tap meant for the old version cannot land on the new one. This matches non-negotiables 3 and 4 (version and hash binding, stale calls refused).

After a decision the sheet shows a result line ("Approved. T-17 has been told.") and closes on tap or after the next request is loaded, never on a timer. The queue count and the card state update from one source.

### 4.4 Read-back card (`ReadbackCard`)

The server's text, word for word, in a card that never fades, collapses or moves while the window is open. Elements: the lines (quantity large, part name, source), the total, the phrase to say ("haan confirm" in the user's script, as now), a ring with a label ("seconds left"), and a tap button as the backup. "What was said" opens an inline list, not a link. The card has a 2 px `--go` border. It leaves only when the server closes the window (confirmed, expired, replaced), and then it changes into the saved or retry state with a 160 ms cross-fade.

### 4.5 Toast (`Toast`)

For information and success only. 5 s, pauses on hover, focus and when the tab loses focus (this is Radix Toast behaviour; Radix says not to hold a toast open to wait for an answer). Never for a pending approval, a read-back, a stale version, a failed commit or an error the user must act on; those are banners or cards. Position: bottom on a phone above the action bar, top right on desktop. Each toast has an icon and a word. Foreground type for results of the user's own action, background for system news.

### 4.6 Empty state (`EmptyState`)

Icon, one sentence that says what is true, one sentence that says what happens next, and one action if there is one. Never "No data". Examples in section 8.

### 4.7 Skeleton (`Skeleton`)

Shown after 200 ms of loading, never before, so quick loads do not flicker. Same shape as the final content. A 1.2 s shimmer, replaced by a static grey when reduced motion is on. Content replaces it with a 160 ms cross-fade. After 8 s it becomes the error state with a retry.

### 4.8 Status chip (`Chip`)

Dot, text, background. Roles: neutral, info, ok, warn, stop. The text is the state in words ("Manager review pending", "Repair authorised"), with the version only on Ops. Chips never carry a number alone.

### 4.9 Risk badge, explainable (`RiskBadge`)

Shows the server's findings, not a score. Three levels from the server's own severity: Clear, Review (amber), Stop (red). The badge reads "Review, 2 reasons" and opens a short list of the findings in plain sentences with the rule that made each one. Examples: "This part was replaced recently" (repeat repair), "More than T-17's limit". There is no 0 to 100 number, because a number invites arguing about the number and cannot be explained by one sentence. Ramp's recommendation line and Brex's flag banner follow the same idea, and both say it is advice, not a verdict. If the server later adds a recommendation, it is shown as "Server suggests: review" and is advisory.

### 4.10 Limit meter (`LimitMeter`)

Exists today (`CapBar`). Change: put the legend next to the marks instead of under the bar, label the marks with the word and the amount, and pass the "over" part in `--stop` with a pattern (diagonal hatch) so it works without colour.

### 4.11 Receipt timeline (`ReceiptTimeline`)

For the saved state: Saved at 14:02, Stock reserved, Sent to ERP, Synced (or "Office update is late. Your work is saved."). Same row component as the action timeline.

### 4.12 Ops board components

- **Health strip** under the Ops header: live sessions, waiting for a manager, p50 and p90 reply time for the last hour, failed commits. Four numbers, each opens its filter. The fleet metrics follow the ElevenLabs and Retell pattern.
- **Call board:** one row per call with job, technician, language, outcome chip, reply latency p50, cost, and time. Click opens the **call detail** with the action timeline, the transcript with the heard text and corrections, a latency table per turn, and the findings. This follows the Vapi and Retell detail pages. All values come from data Core already stores or a read route to add through a change request.
- **Live event feed** keeps its position, shows a pause switch, and loads the last 50 events when the page opens so it is not empty for a late watcher.

## 5. Motion

Motion signals state change. It is never ambient.

| Token | Value | Use |
|---|---|---|
| `--dur-instant` | 80 ms | Press feedback, focus ring |
| `--dur-fast` | 160 ms | Cross-fade of state, chip colour, icon swap |
| `--dur-base` | 240 ms | Row enter, sheet open, card expand |
| `--dur-slow` | 360 ms | Sheet close on a phone, page level change |
| `--ease-out` | `cubic-bezier(0.2, 0, 0, 1)` | Things entering or growing |
| `--ease-in` | `cubic-bezier(0.4, 0, 1, 1)` | Things leaving |
| `--ease-linear` | `linear` | Countdown rings and level meters only |

These values are our decision. They are in the same range that Material 3 and Radix examples use (a Radix example uses a 100 ms ease-out for swipe out), but I could not read the M3 token page, so I do not quote it.

Rules:
1. Animate `opacity` and `transform` only. Never `height`, `width`, `top` or `left`, except through a measured wrapper for the sheet.
2. Enter: fade plus 8 px move, 240 ms, ease-out. Exit: fade, 160 ms, ease-in. Use Radix `data-state` attributes (`open`, `closed`) as the hook if the primitives are adopted, or a class pair if not.
3. At most two things move at once. A new timeline row moves, the older rows only fade their detail.
4. Loops: only the listening level ring, the thinking dots, the reconnect ring and the skeleton shimmer. Every loop stops when its state ends.
5. No motion on a screen that has a pending approval or read-back, except the countdown and the state band.
6. Sound and vibration (`navigator.vibrate`) are optional signals, set in the menu, and never the only signal of a state.

Reduced motion (`prefers-reduced-motion: reduce`, already a global rule in `base.css` line 28, and the WCAG technique C39 for SC 2.3.3):
- All transitions become instant, except opacity changes, which stay at 80 ms (opacity is not motion in the WCAG definition).
- Loops are replaced by a static state: listening shows a solid ring whose thickness steps with volume in three levels, thinking shows three static dots with the word, skeleton is flat grey.
- Sheets appear without a slide.
- The user can also turn motion off in the menu (a stored preference), which sets the same class. This covers SC 2.3.3 for people whose system setting is not set.

## 6. Content fade rules

"Fade" means opacity goes down, then the element is removed from view. Removed content is always still in the timeline or the log.

| Content | Fades? | Rule |
|---|---|---|
| Pending approval card (manager) | Never | Stays until approved, rejected, superseded or expired. Superseded cards stay, struck through, with "See new". |
| Waiting for manager (technician) | Never | Stays with the seconds counter. |
| Read-back card and its countdown | Never | Leaves only on a server event. |
| Stale or superseded banner | Never | Needs a tap. |
| Error that blocks the next step | Never | Banner with a retry. |
| Cancel and "undo" affordance | Never while valid | Hides only when the server says it is too late. |
| Over-limit or repeat-repair findings | Never | They are the reason for the approval. |
| Partial transcript | Yes | Replaced in place by the final text, 80 ms cross-fade. |
| Timeline detail text of old rows | Collapses after 10 s | One line stays. Blocked and failed rows stay open. |
| Success toast | Yes | 5 s, paused on hover and focus. |
| "Listening" hint ("Say: Valve badalna hai") | Yes | Fades after the first utterance. Returns on idle after 30 s. |
| Skeleton | Yes | Cross-fades to content. |
| Saved receipt summary | After 60 s it folds to a one-line chip | The receipt stays under the job. |
| Ops live feed rows | Never removed | Older rows scroll away. A pause switch holds the list still. |

## 7. Colour roles and contrast

Tokens in `tokens.css` stay. Ratios are computed from the hex values (WCAG relative luminance). Text needs 4.5:1, large text and control borders 3:1. The existing test `src/core/contrast.test.ts` should absorb the new pairs.

| Role | Foreground on background | Ratio | Result |
|---|---|---|---|
| Text on page | `#14181f` on `#f4f5f7` | 16.31 | pass |
| Muted text on card | `#4a5565` on `#ffffff` | 7.56 | pass |
| Muted text on page | `#4a5565` on `#f4f5f7` | 6.93 | pass |
| Accent on card | `#174ea6` on `#ffffff` | 7.85 | pass |
| White on accent button | `#ffffff` on `#174ea6` | 7.85 | pass |
| White on go button | `#ffffff` on `#0b5d2a` | 8.04 | pass |
| White on stop button | `#ffffff` on `#a8201a` | 7.28 | pass |
| Warn text on warn background | `#5a3a00` on `#fff3d1` | 9.31 | pass |
| Ok text on ok background | `#0b5d2a` on `#e5f4ea` | 7.06 | pass |
| Stop text on stop background | `#6e100c` on `#fceceb` | 10.52 | pass |
| Info text on info background | `#123f86` on `#e8effb` | 8.73 | pass |
| Control border on page | `#7a8494` on `#f4f5f7` | 3.47 | pass (3:1) |
| Control border on card | `#7a8494` on `#ffffff` | 3.78 | pass (3:1) |
| **New** speaking teal on card | `#0b5d5d` on `#ffffff` | 7.67 | pass |
| **New** white on brand header | `#ffffff` on `#0e2a5c` | 13.96 | pass |
| **New** soft brand text on header | `#c2d3f2` on `#0e2a5c` | 9.24 | pass |
| **Fail** warn border as the only edge | `#e0b84a` on `#ffffff` | 1.89 | fails 3:1, so a warn chip always has text and a dot, and the border is decoration |

Proposed dark theme, for the Ops board only (page `#12161d`):

| Role | Colour | Ratio on `#12161d` |
|---|---|---|
| Text | `#e8eaed` | 15.04 |
| Muted | `#aab2bf` | 8.49 |
| Accent | `#8ab4f8` | 8.60 |
| Go | `#6fd08c` | 9.56 |
| Stop | `#ff9b94` | 8.95 |
| Warn | `#f3c969` | 11.54 |

All pass 4.5:1. Dark is optional and Ops only: a wall display in a control room is the one place where a dark console is justified.

State colour roles: listening `--accent`, hearing you `--accent` filled, checking amber, speaking teal, waiting amber, ready to confirm `--go`, failed `--stop`. Not used for state: red for anything that is not an error or a stop, green for anything that is not safe to do.

## 8. Copy rules (en, hi-en, te-en)

Source of truth stays `core/copy.ts`. All lines below marked **proposed** need the owner and a native speaker, and belong in `docs/ux/native-review-list.md`. Existing strings are reused where they exist ("Listening", "Sun raha hoon", "Vintunnanu" and so on).

Rules:
1. Technician lines are at most seven words. Verb or state first. One idea per line.
2. Part names, "confirm", "cancel", "manager", "depot" and "van" stay in English (as `copy.ts` already says).
3. Digits for numbers. Units after the number ("2 kg"). Rupees as `₹6,400`.
4. Never say "approved", "confirmed" or "saved" until the server says so, in any language.
5. Say what happens next in every wait and every error: "I will tell you when they answer."
6. No ids spoken or shown to the technician (WO numbers only in the small subtitle).
7. Errors say what happened, what is safe, what to do. "Voice stopped. Your work is saved. Tap Start."
8. No long dashes, no emoji, no jokes.
9. Manager and Ops text is English only unless their profile language is set; reasons ("Why you?") use the same sentence in every role.

| Key | en | hi-en | te-en |
|---|---|---|---|
| listening | Listening | Sun raha hoon | Vintunnanu |
| speaking | Speaking | Bol raha hoon | Matladutunnanu |
| thinking (proposed) | Checking | Check kar raha hoon | Check chesthunnanu |
| mic off (proposed) | Mic off | Mic band hai | Mic off lo undi |
| waiting for manager | The manager is looking | Manager dekh rahe hain | Manager chustunnaru |
| saved | Done | Ho gaya | Ayipoyindi |
| step: part found (proposed) | Part found | Part mil gaya | Part dorikindi |
| step: covered (proposed) | Covered by contract | Contract mein covered | Contract lo covered |
| step: repeat repair (proposed) | This part was replaced recently | Yeh part haal mein badla tha | Ee part ippude marchaaru |
| step: over limit (proposed) | More than your limit | Aapki limit se zyada | Mee limit kanna ekkuva |
| step: stock (proposed) | Stock checked | Stock dekh liya | Stock chusanu |
| step: sent to manager (proposed) | Sent to the manager | Manager ko bheja | Manager ki pampanu |
| read-back prompt | Say "haan confirm" | "Haan confirm" boliye | "Haan confirm" cheppandi |
| voice failed (proposed) | Voice stopped. Your work is saved. Tap Start. | Voice ruk gayi. Aapka kaam save hai. Start dabaiye. | Voice aagindi. Mee pani save ayyindi. Start nokkandi. |
| empty queue (manager) | Nothing is waiting for you. New requests appear here. | n/a | n/a |
| empty feed (Ops) | No events yet. They appear as people work. | n/a | n/a |

The Telugu lines are my best attempt at romanised Telugu in the style of the existing catalogue and may be wrong. Treat them as drafts.

## 9. Role mockups

Static HTML in `docs/ux/mockups/`. All three use one stylesheet (`fs.css`) so the shell is provably the same.

| File | Shows |
|---|---|
| `mockups/index.html` | Links to the three pages |
| `mockups/technician.html` | Phone frames: listening with timeline, waiting for manager, read-back, saved with receipt timeline. A 1280 view of the same shell |
| `mockups/manager.html` | Phone: queue and approval sheet with a sticky footer and an over-limit meter. 1280: two pane layout |
| `mockups/ops.html` | Dark board: health strip, call board, call detail with action timeline. Phone view of the same shell |

Screenshots of the three pages are in `docs/ux/benchmark/mockup-*.png`. The mockups are pictures of intent. They are not tested for focus order or screen readers.

## 10. Task list for other agents

Effort: S under half a day, M about a day, L two to three days. Risk: low, medium or high (touches safety or a frozen file). "Depends" says which parallel research the task should wait for, without my having read it.

| # | Task | Files likely touched | Effort | Risk | Depends |
|---|---|---|---|---|---|
| 1 | **Motion and state tokens.** Add `--dur-*`, `--ease-*`, state colours, `--fs-4xl` if wanted. Extend the contrast test. Add a motion preference to prefs. | `styles/tokens.css`, `styles/base.css`, `core/contrast.test.ts`, `core/prefs.ts` | S | low | none |
| 2 | **Copy for states and timeline steps** in three languages, plus entries in the native review list. | `core/copy.ts`, `docs/ux/native-review-list.md`, copy tests | S | low (needs native review before shipping te-en) | none |
| 3 | **`LiveState` component** with the ten states, the helpers, reduced-motion behaviour, and a unit test per state. Replace the mic strip. | `components/ui/LiveState.tsx` (new), `components/tech/*`, `components/VoicePanel.tsx`, `styles/tech.css` | M | low | technician research (placement and size on the job screen) |
| 4 | **`ActionTimeline` component**, fed from the draft view, findings and existing events. If a step has no event, write a change request instead of guessing. | `components/ui/ActionTimeline.tsx` (new), `screens/Tech.tsx`, `core/vocab.ts`, `docs/change-requests.md` | L | medium (must not imply the model decided anything) | technician research |
| 5 | **Shared shell** (`AppShell`) used by all three roles, with the technician job row. | `App.tsx`, `components/ui/AppShell.tsx` (new), `components/tech/TechHeader.tsx`, `styles/components.css` | M | medium (touches every screen) | technician research (header content), dashboards research (Ops tabs) |
| 6 | **`ApprovalSheet`** on the existing `Sheet`, sticky footer with reserved padding, stale swap rule, one source of state after a decision. | `screens/Manager.tsx`, `components/DraftCard.tsx`, `components/ui/Sheet.tsx`, `styles/manager.css` | M | medium | dashboards research (manager layout). Also wait for the approval-sync fix to merge, since both edit the same files |
| 7 | **`RiskBadge`** showing server findings with reasons, used in manager and Ops rows. | `components/ui/RiskBadge.tsx` (new), `DraftCard.tsx`, `Ops.tsx` | S | low | none |
| 8 | **Ops live feed history:** load the last 50 events on open, add a pause switch. May need a read route. | `screens/Ops.tsx`, `core/*`, `docs/api.md` (frozen), `docs/change-requests.md` | M | high if a route is added (frozen `api.md`, route test) | dashboards research |
| 9 | **Ops call board and call detail** with health strip, latency and cost per call. Needs data Core may not expose yet. | `screens/Ops.tsx`, `components/ops/*` (new), `docs/change-requests.md` | L | high | dashboards research |
| 10 | **Read-back card hierarchy:** label the ring, never-fade rule, inline "what was said". | `components/ReadbackCard.tsx`, `components/ConfirmRing.tsx`, `styles/tech.css` | S | low (must keep the arming logic untouched) | technician research |
| 11 | **Receipt timeline** for the saved state. | `components/ReceiptPanel.tsx`, `components/tech/SavedView.tsx` | S | low | technician research |
| 12 | **Toast rules:** one `aria-live` region, 5 s with pause, no decisions in toasts. | `components/ui/Toasts.tsx` | S | low | none |
| 13 | **`LimitMeter` legend** beside the marks, hatch for the over part. | `components/CapBar.tsx`, `styles/manager.css` | S | low | none |
| 14 | **Hide the start action while waiting for a manager** and show the counter plus a "leave and do another job" action. | `components/tech/ActionBar.tsx`, `WaitingView.tsx` | S | low | technician research |
| 15 | **Dispatch card density** at 375: two lines per work order, details in a sheet. | `components/ui/DataTable.tsx`, `components/OpsDispatchPanel.tsx` | S | low | dashboards research |
| 16 | **Ops dark theme** behind a switch. | `styles/tokens.css`, `styles/ops.css` | M | low | dashboards research |

### Status of foundation tasks (branch `claude/ui-foundation-3ff715`)

| Task | State |
|---|---|
| 1 Motion and state tokens | Done: control, arrival and exit tiers and the speaking pair are in `tokens.css`. The stored motion preference in `prefs` is not added; motion follows the system setting. |
| 3 `LiveState` | Component and `liveStateOf` done and tested. Not yet placed on the technician screen (technician session). |
| 5 Shared shell | Done: `AppShell`, three old headers removed. |
| 6 `ApprovalSheet` | Shell done (props only). Wiring into `Manager.tsx` is for the manager session. |
| 7 `RiskBadge` | Done (reasons only, no score). Not yet used in rows. |
| 12 Toast rules | Done (5 s, pause on hover, focus and hidden tab). |
| 13 `LimitMeter` | New component done. `CapBar` is still in use until the manager session swaps it. |
| 17 Paper and Indigo | Done, contrast test extended. |
| 18 Inter and type scale | Done, 48 kB added (`docs/runbook.md`). |
| 19 Arrival tier and sheet motion | Done in `Sheet`. |
| 20 First page | Done. |
| 4, 22 `ActionTimeline` | Exists from the action-view work, restyled by the new tokens only. |
| 2, 8 to 11, 14 to 16, 21, 23 | Not started (copy for steps, Ops feed and board, read-back hierarchy, receipt timeline, dispatch density, `StreamingText`, Ops dark theme). Ink Night tokens exist as the `.ink-night` class for task 23. |

Notes on the finished work are in `docs/ux/foundation/README.md` and `components.md`.

### Status of dashboard tasks (branch `claude/dashboards-ui-df3e25`)

| Task | State |
|---|---|
| 6 `ApprovalSheet` wired into the manager screen | Done. Cards with `RiskBadge` and `LimitMeter`, decision in the sheet, version and hash bound as before. `CapBar` removed. |
| 7 `RiskBadge` in rows | Done on the manager cards. Not used on Ops by design: Ops sees no approval content. |
| 9 Ops board | Partly: figure tiles, jobs by state, technicians, sync, voice health from `GET /v1/dashboard`. No call board or call detail. |
| 12 Toast rules | Used for a new request and for the result of the manager's own decision. |
| 13 `LimitMeter` swap | Done. |
| Profile pages | Done for all three roles at `/profile`. |
| 8 Ops feed history, 15 dispatch density, 16 Ops dark theme | Not started. Dispatch and Team have loading and retry states. |

Notes and screenshots: `docs/ux/dashboards-ui/README.md`.

### Suggested order

1. Task 1 and 2 first (no dependency, unlock the rest).
2. Task 3 and 4 next. They answer the biggest gap (the technician cannot see the system work) and are the centre of the 90 second demo.
3. Task 5 (shell) once the technician header is settled.
4. Task 6 (approval sheet) after the approval-sync fix merges.
5. Task 8 as the first Ops step, because an empty feed is the second biggest gap. Raise the change request early so the owner can decide while the UI work runs.

Verification for any task: `make web-lint`, `make web-test`, `make web-build`, then check 375x812 and 1280x800 for sideways scroll (`document.documentElement.scrollWidth` equals the window width), target sizes from section 3, and reduced motion turned on in the browser.

### Status of the technician screens (branch `claude/tech-screens-ba920d`)

| Item | State |
|---|---|
| 3 `LiveState` placed | Done: `LiveBand` under the header, driven by the voice reducer, the measured mic level, the draft phase. "Checking" is not wired (no signal). |
| 10 Read-back card hierarchy | Done: `ReadbackCardShell` with a labelled ring, never fades, arming logic untouched. |
| 11 Receipt timeline | Done as three rows (saved, stock reserved, office). |
| 12, 14 | Done: waiting card never fades, "Other job" replaces START while waiting with the mic off. |
| Draft change marks (UI-6) | Done: changed, new and removed lines carry a word, a static highlight and one polite announcement. |
| Recovery states (UI-7) | Done: one card for mic blocked, no mic, lost, no network, server; paused and ended with a resume. en, hi-en, te-en, tested. |
| Honest settings (UI-3) | Done: Noisy place hidden, vibration only where it works, two notes. |
| Not done | Job brief (UI-4), noisy mode (UI-9), room check (UI-10), moment cards (UI-11), action timeline on the phone, repeat flag on the job card. |

Differences from the mockups and screenshots: `docs/ux/tech-screens/README.md`.
