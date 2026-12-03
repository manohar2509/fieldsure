# Manager and ops UX review and redesign

Date: 4 Dec 2026. Shorter companion to `technician-ux-review.md`. Same method and same limits: I walked the real screens at 375x812 (manager) and desktop (ops) on a private database with a scripted draft, no live Gemini. Section numbers in `technician-ux-review.md` are cited where they apply.

## 1. Manager (Priya, M-03, second phone)

### 1.1 What happens today (hero, measured)

| Step | What Priya does | Touches |
|---|---|---|
| Open the app (session already open) | Nothing arrives. No sound, no vibration, no badge. She must be looking at the page. | 0 |
| See the request | A list row: "WO-4412 · Sunrise Hospital (demo) / Version 5 · ₹8,000.00 / PT-01 was replaced on WO-4301, 19 days ago; Visit charge exceeds technician authority" | 0 |
| Open it | Tap the row | 1 |
| Reach the buttons | Scroll. Approve and Reject are at y=1056 on a page 1149 px high at 812 px viewport. | 1 scroll |
| Decide | Tap Approve (95x44) next to Reject (80x44), both the same blue, 8 px apart | 1 |
| See the result | The confirmation line "Approved. This decision applies to version 5." is at the top of the card, off screen after scrolling. What she sees is two greyed buttons. | 0 |
| Technician corrects (2.5 kg to 2 kg) | A new row "Version 6 · ₹6,400.00" appears at the top of the list. The old v5 card stays open, faded, with "Approved. This decision applies to version 5." still printed. No alert. | 0 |
| Approve v6 | Scroll up, tap row, scroll, tap Approve | 2 taps, 2 scrolls |

Total for the hero: 3 taps and 3 scrolls, with two decisions made by looking at a table, three limit numbers and a hash.

### 1.2 Problems, ranked

**M-P0-1. A new request makes no signal.** Evidence: `Manager.tsx` only re-fetches on SSE events; nothing plays a sound, vibrates, sets the page title or shows a badge. The technician is waiting; the only wait cue is the manager looking at the page. Every minute of silence is a minute the technician stands there.

**M-P0-2. Approve and Reject look the same and sit side by side.** Evidence (measured): both background `rgb(11, 92, 173)`, Approve x 33 to 128, Reject x 136 to 215. A wrong tap approves a charge or rejects a job. Approval is also irreversible for that version.

**M-P0-3. Stale or superseded cards still say "Approved".** Evidence: after the technician changed v5 to v6, the v5 card kept "Approved. This decision applies to version 5." and a faded look (`.superseded`, opacity 0.65). A manager reading quickly may think the job is approved. The correct message is "This was replaced. Look at the new request." In `Manager.tsx` the `decided` text is kept even when `current` disappears.

**M-P1-1. The card does not fit a phone.** Evidence: `document.documentElement.scrollWidth` 411 against `clientWidth` 375 on the manager page (S6). The table and the long "technician T-17" line overflow; the right side of "Customer charge" is cut. Cause: `.two-column` with a table that has no `min-width: 0` and no responsive table layout in `styles.css`.

**M-P1-2. The decision is made from system words.** Evidence: "Version 5 · hash ef29f43d", "PT-01 · DEPOT-MADHAPUR", "RF-410A · V-17", "Visit charge exceeds technician authority", "Already authorised this visit ₹0.00", "Technician limit ₹3,000.00", "Client limit ₹8,000.00", "Decision note (optional)". The manager must compare ₹8,000 against ₹3,000 and ₹8,000 in her head to know which cap is the problem. The safety explanation "Approval applies to the exact version and charge shown here." is true but abstract.

**M-P1-3. Decision order is buried.** The reasons (why this needs me) are third, after name and hash. The charge is below the table. The buttons are last. The first thing a manager needs is: who, why, how much, and what happens if I say yes.

**M-P1-4. No "ask" and no structured rejection.** Spec section 11 lists "Approve / Reject / Ask with note". Today there is Approve and Reject only, and a free text note. The reject reason reaches the technician's agent as `<reason code>` (spec 4.2), but the screen sends only a free note. Typing on a phone is slow.

**M-P2-1. Refresh button.** "Refresh requests" is the first control on the page, the largest, and unnecessary with a live stream. It also invites a wrong tap.

**M-P2-2. Cancellation FYI cards** show ids ("Compensation receipt", "Original authorisation") and a long dated time. A manager needs: "Ravi cancelled 2 kg gas on WO-4412. Customer declined. Value dropped from ₹6,400 to zero."

**M-P2-3. Connection state.** "Live updates are reconnecting. Refresh before deciding." is plain text between a heading and a button, easy to miss. Deciding on stale data is blocked by the server through version and hash, so the real safety is intact; the screen should still show it clearly.

### 1.3 Redesign: the approval card

Principles: first the decision, then the evidence. The safety meaning stays on the screen in plain words. Version and hash are not shown but still sent with the decision.

Arrival: a vibration (two short) and a rising two-note sound, the page title becomes "(1) Manzoori chahiye", the screen wake lock stays on while the manager screen is open, and a banner slides to the top. With a service worker and web push (Release 3), the same alert arrives with the screen off. In Release 1 the page must be open; say so in the first run for managers.

Wireframe (375 px wide):

```
+--------------------------+
| Manzoori chahiye (1)  [=]|
|                          |
|  Ravi ko chahiye         |
|  Sunrise Hospital        |
|  VRF-02    Job 4412      |
|                          |
|  Kyun aapko?             |
|  * Sensor 19 din pehle   |
|    badla tha             |
|  * Charge Ravi ki limit  |
|    se zyada              |
|                          |
|  Kya                     |
|  1  Pressure sensor      |
|     covered, depot       |
|  2.5 kg  Gas             |
|     customer: 8,000      |
|                          |
|  Customer ka total 8,000 |
|  [=====limit====|]  8,000|
|  Ravi ki limit 3,000     |
|  Client ki limit 8,000   |
|                          |
|  +--------------------+  |
|  |  MANZOOR  (green)  |  |
|  +--------------------+  |
|                          |
|  [ Poocho ]  [ Mana ]    |
+--------------------------+
```

- Approve is the only green, full width, 72 px, at the bottom. "Poocho" and "Mana karo" are secondary, 56 px high, side by side, 24 px above-below gap from Approve, grey outline (Reject has red text, not a red fill, so a mis-tap is less likely and less costly).
- "Mana karo" opens a bottom sheet with 4 quick reasons ("Quantity zyada hai", "Dusra part lo", "Pehle check karo", "Customer se baat karo") and an optional voice note button (dictation by the phone keyboard). It sends one reason code to the technician's agent. This uses the existing `note` field; a `reason` field is an additive change (plan item M-3).
- "Poocho" sends a short question to the technician's screen (needs a new message path; Release 3). Until then it is hidden.
- A confirm step for Approve is not added: the approval is bound to version and hash on the server and is superseded by any correction. If tests show wrong approvals from accidental taps, add an undo bar ("Manzoor kiya, 5 s mein badal sakte ho") only if the server can cancel an approval before the technician's window opens; today it cannot, so do not promise it.
- After the decision: a full-screen result "Manzoor kiya. Ravi ko bata diya." with the same chime, then the list. The result is at the point where the thumb is, not at the top of the card.
- When the technician changes the order while the card is open: the whole card turns amber with "Ravi ne badal diya. Naya dekho." and one button "Naya dekho" that opens the new request. The old card has no Approve button and no "Approved" text.
- The safety line, in plain words and in the manager's language, at the bottom in small type: "Aap isi order ko manzoor kar rahe ho. Order badla to manzoori khatam." (Hinglish [REVIEW]).
- Cap state is drawn, not listed: a bar with the technician cap and the client cap as marks and the total as a fill. The text states which cap is crossed ("Ravi ki limit paar"). The server still computes and decides (`caps` in the approval payload).

Queue: if more than one request, a list of cards sorted oldest first with the wait time on each ("3 min se"). Only one is open at a time. Cancellation FYI items collapse under "Customer ne mana kiya (2)" with a one-line summary each and no action.

### 1.4 Manager copy deck

[REVIEW] on all Hinglish and Telugu-English. Manager language is set per user like the technician's (`/v1/me/preferences`).

| Key | English | Hinglish [REVIEW] | Telugu-English [REVIEW] |
|---|---|---|---|
| title | Needs your OK ({n}) | Manzoori chahiye ({n}) | Meeru ok cheppali ({n}) |
| who | {tech} needs this | {tech} ko chahiye | {tech} ki kavali |
| why heading | Why you? | Kyun aapko? | Meeku enduku? |
| repeat | The sensor was replaced {n} days ago | Sensor {n} din pehle badla tha | Sensor {n} rojula kritam maarcharu |
| over tech cap | The charge is more than {tech}'s limit | Charge {tech} ki limit se zyada | Charge {tech} limit kante ekkuva |
| what heading | What | Kya | Emi |
| customer total | Customer pays {amt} | Customer ka total {amt} | Customer ki total {amt} |
| tech limit | {tech}'s limit {amt} | {tech} ki limit {amt} | {tech} limit {amt} |
| client limit | Client's limit {amt} | Client ki limit {amt} | Client limit {amt} |
| approve | APPROVE | MANZOOR | OK CHEYYI |
| reject | Reject | Mana karo | Vaddu |
| ask | Ask | Poocho | Adugu |
| reject reasons | Too much quantity / Use another part / Check first / Talk to the customer | Quantity zyada hai / Dusra part lo / Pehle check karo / Customer se baat karo | Quantity ekkuva / Vere part teesuko / Mundu check cheyyi / Customer tho matladu |
| done | Approved. {tech} has been told. | Manzoor kiya. {tech} ko bata diya. | Ok chesaru. {tech} ki cheppanu. |
| changed | {tech} changed the order. See the new one. | {tech} ne order badal diya. Naya dekho. | {tech} order maarchaaru. Kotta di chudandi. |
| safety line | You approve exactly this order. If it changes, the approval ends. | Aap isi order ko manzoor kar rahe ho. Order badla to manzoori khatam. | Meeru ee order ne ok chestunnaru. Maaristhe anumathi ayipothundi. |
| connection | No connection. Do not decide yet. | Net nahi hai. Abhi decide mat karo. | Net ledu. Ippude decide cheyyakandi. |
| fyi | Customer said no ({n}) | Customer ne mana kiya ({n}) | Customer vaddannaru ({n}) |
| fyi line | {tech} cancelled {qty} {part} on job {wo}. Charge went from {a} to {b}. | {tech} ne job {wo} pe {qty} {part} cancel kiya. Charge {a} se {b}. | {tech} job {wo} lo {qty} {part} cancel chesaru. Charge {a} nundi {b}. |

### 1.5 Manager measurements

Targets for Release 1 (starting points to test): time from request arrival to decision under 30 s median when the manager is told by sound, not by watching; taps 1 for the approve path (open from the alert plus 1 tap on Approve, from 3 taps and 3 scrolls); zero approvals of a superseded card (server already blocks; the screen must not look approved); zero wrong-button taps in a test with 20 requests of mixed approve and reject.

## 2. Ops (O-01, desktop, shown to judges)

### 2.1 What happens today

Ops opens at "Event timeline" on the left and "Job and draft" on the right. On my walk, after the whole hero job had finished, the timeline said "Event stream: connected" and "No events yet." because events are only listed while the page is open (`Ops.tsx` keeps rows in React state and does not load history). After I selected WO-4412 the right column showed the job's limits, stock after the reservation, the cancellation draft, the cancellation receipt, "Load service report", "Safety stress checks" (five buttons) and "Team & onboarding" (a form and a user table).

### 2.2 Problems, ranked

**O-P0-1. The judge view has no story.** Spec section 11 asks for a timeline with real timestamps, a before and after DB panel (depot PT-01, van RF, estimate, work order), a mock FSM or ERP panel with version, latency badges (first meaningful audio, barge-in stop, backend decision), reason-coded rejections, and stress buttons. Today there is a timeline of event names and ids, a stock table of the current state (no before and after), no latency badges, and no ERP panel (the receipt panel shows "ERP sync is pending" and "Attempts: 0"). A judge who arrives mid-demo sees nothing happened.

**O-P0-2. Timeline has no history.** "No events yet." after a finished job. Evidence: `Ops.tsx` `useCoreEvents` and local `rows` state. A page reload loses the story. The server has the events; the page does not ask for the past.

**O-P1-1. Raw names.** Timeline columns "Time, Event, Work order, Correlation, Version"; correlation ids; event names from `events.py`. Fine for engineers, not for a judge. Map each event to a plain sentence ("Manager approved version 5") and keep the raw name on hover.

**O-P1-2. Stress buttons are unexplained.** Five buttons "Reset demo, Stale approval, Duplicate retry, Last unit race, Fake approval claim" with a one-line result: `Stress stale_approval: blocked (STALE_VERSION)`. A judge does not know what was tried or why blocking is good. "Reset demo" sits among them with the same look, one tap from erasing a live demo (no confirmation).

**O-P1-3. Onboarding form.** Evidence: the invite row has placeholders "Full name" and "Google email" and unlabelled selects (role, language `hi-en`, van). The language values show codes. After "Invite" there is no clear outcome: the notifier is fail-open (`HANDOVER.md`: portable SMTP invite email notifier), so an invite can succeed with no email sent, and the form needs to say which happened and give a copyable link (`/login?email=...` already exists in `App.tsx`). Assigning a job is a separate form with two selects further down; it should be a button on the job row. Disable has no confirmation.

**O-P2-1. Layout.** Two equal columns with all the panels stacked in the right one (about 5 screens). At 1280 px the right column needs scrolling past the stress buttons to reach onboarding. On a projector the text is small.

**O-P2-2. Mixed audiences in one page.** Judges (read only story) and the admin (forms) share one page. Separate them.

### 2.3 Redesign

Two tabs at the top of ops: "Live" (judge view) and "Team" (onboarding). Default is Live.

**Live (judge view), projector layout at 1280x720:**

```
+------------------------------------------------------------------+
| FieldSure   Live | Team                     (o) connected   [=]  |
+------------------------------------------------------------------+
| Job 4412 Sunrise Hospital VRF-02    Step: 6 of 10  Manager approved|
+----------------------+-------------------------+-----------------+
| WHAT HAPPENED        | STOCK AND MONEY         | OFFICE (ERPNext)|
| 10:02:11 Ravi asked  |        before   now     | Reservation  ok |
|   valve, sensor, gas | Depot PT-01  1       1  | Quotation    ok |
| 10:02:19 Ravi said   | (reserved)   0       1  | Visit        ok |
|   no valve (stopped  | Van gas   5000    5000  | Sync v2 synced  |
|   in 180 ms)         | (reserved)   0    2000  |                 |
| 10:02:31 Gas 2.5 kg  | Estimate    0   6,400   | Latency         |
| 10:02:48 Manager     | Work order  open  auth. | first audio 0.9s|
|   asked              |                         | stop talking 0.2|
| 10:03:05 Priya OK v5 |                         | decision 0.1 s  |
| 10:03:12 Ravi        +-------------------------+-----------------+
|   changed to 2 kg    | PROVE IT IS SAFE                         |
|   Old OK voided      | [Old approval]  [Same request twice]     |
|                      | [Last unit]     [Fake "approved" claim]  |
+----------------------+-------------------------------------------+
```

- Left: a plain-language timeline with real times, loaded from history on open (needs an events history route or reading the last N events; the existing SSE stream has a resync path, `onResync`, which suggests replay may exist; verify, otherwise a small read-only history route is needed and `docs/api.md` is frozen so it needs a change request).
- Middle: before and now for the four numbers the spec names. "Before" is the value at the start of the selected job's draft, so the change is visible. Values stay in integer paise and base units in code and are formatted only for display.
- Right: ERP records and sync state in words, and latency badges. Latency values must come from the voice gateway; if they are not emitted today, the plan item O-4 adds them as telemetry events (Worker or Voice owner), not guesses. Show "not measured yet" rather than an invented number.
- Bottom: the stress checks renamed in plain words, each with a one-line description before the click and an expected result sentence after: "Tried an old approval. Blocked: the order had changed." The code stays in small type. "Reset demo" moves to the menu with a confirm sheet ("Sab demo data hat jayega").
- Large type for the projector: base 20 px, headings 28 px, a "Projector" switch for 24 px.
- Story stepper: the 10 hero steps from spec 3.1 as a row of dots that fill as events arrive, so a judge sees "Step 6 of 10".

**Team (onboarding):**

- A three step invite: 1 name and email (labelled fields), 2 role (cards for Technician, Manager, Ops with one line each), 3 for technicians: language (cards in own script) and van. A review step then "Invite".
- Outcome panel: "Invite saved. Email sent" or "Invite saved. Email was not sent. Copy this link" with a copy button and the `/login?email=` link. Never show only a success without telling whether the email went.
- Job assignment as an "Assign" button on each open job row in a "Jobs" table, with a technician picker in a sheet.
- Users table with plain role names, last sign in, and status; Disable asks first ("Priya ab login nahi kar paayegi. Pakka?").
- Labels for every field; no placeholder only; language shown as "Hindi + English", not `hi-en`.
- Empty state for a new organisation: "Pehle ek technician bulao" with the one button.

### 2.4 Login and first run for manager and ops

- Manager: after login a one-screen explanation: "Jab technician ko aapki manzoori chahiye, yahan sound aayegi. Is page ko khula rakho." with a test sound button and the vibration test, then a note about web push when it exists. Language choice as in the technician first run. 3 taps.
- Ops: land on Live. If no job is open, the stepper says "Koi job nahi chal rahi. Demo shuru karo" with the three demo steps.
- Both: the same login page as the technician (section 9 of the technician review), no ids on buttons.

### 2.5 Judge-facing risks

- A polished story panel must show measured numbers only. Fake latency badges would damage the "measured denominator" commitments in the spec (section 1, item 5).
- Before and after values need a stored snapshot at draft start; if Core does not provide it, do not compute it on the client from guesses.
- Reset demo is destructive; keep it behind a confirm and the ops role (already enforced on the server).
