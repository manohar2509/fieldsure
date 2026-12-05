# UI benchmark: where FieldSure lags

Date: 5 Dec 2026. Branch base: `main` at `e5556b1`. Screenshots are in `docs/ux/benchmark/`, taken with a scripted headless browser at 375x812 and 1280x800.

## How the screens were produced

- Core on a throwaway database (`ui_benchmark` on the compose Postgres, seeded with `services.core.db.seed`), demo login on, `ERP_MODE=fake`.
- Vite with `VOICE_URL` pointed at the fake voice server (`npm run dev:voice`). The fake server answers with a tone and the transcript "do pressure sensor badlo", so the live screens show the fake reply, not Gemini.
- Draft states (pending approval, read-back open) were staged with the same workflow functions the integrity tests use, through a script kept outside the repo. The manager approval was done in the UI. The read-back text, the "haan confirm" tap and the saved state are real Core output.
- Not seen: real speech, real read-back audio arming, Ops event rows (the feed was empty, see gap 2), the Telugu and English variants of each screen, a screen reader, a real phone.

## Ranking: effect on a judge watching the 90 second demo

Order is by what a judge sees in the first 90 seconds. Cause is one line.

| Rank | Gap | Where | Screenshot | Cause |
|---|---|---|---|---|
| 1 | The technician cannot see the system work. Between speaking and the basket there is a tiny "Bol raha hoon" strip and two chat bubbles. No action timeline (part found, coverage checked, stock checked, cap checked, sent to manager). No partial transcript and no confidence. | Technician live | `tech-live-375.png`, `tech-live-1280.png` | `voice/protocol.ts` has no partial or confidence message. `Tech` shows only state text and the turn list. Tool results never reach the screen. |
| 2 | The Ops board is empty exactly when the demo needs it. "Nothing has happened yet" showed after a full approve and confirm flow, while the job list beside it correctly showed "Repair authorised". There is no per-call outcome, latency, cost or live sessions count. | Ops Live | `ops-live-events-1280.png`, `ops-live-1280.png` | The feed only shows events received after the page opened, and the page holds no call-level data. Vapi, Retell and ElevenLabs all lead with exactly this view. |
| 3 | Manager approval is one long scroll on a phone, and the sticky action bar covers the end of the content. At 375 the page is 1,076 px tall, and the "Client's limit" legend line sits under the bar. The decision has no emphasis over the evidence, and there is no sheet or modal that holds the decision still. | Manager | `manager-queue-full-375.png`, `manager-queue-1280.png` | Approval is a card in a page, with a fixed bar over it. No bottom padding equal to the bar height. |
| 4 | The live state is one small strip that looks the same when idle and when listening. "Mic band hai" is a grey strip with a faint signal icon. On the home and ready screens nothing says "this is a voice product". | Technician ready and live | `tech-ready-375.png`, `tech-live-375.png` | The strip is one component with colour only changing slightly. No size or motion change per state. LiveKit and Granola both make the state the largest object. |
| 5 | The three roles do not share a shell. Technician has an avatar-only header and a back row, manager and Ops have a brand mark plus a tab plus a user menu, and the technician at 1280 is a 544 px column on a grey page. Only the login screen has the dark brand panel. | All | `tech-home-375.png`, `manager-queue-375.png`, `ops-live-1280.png`, `login-375.png` | Each screen owns its header. The tokens are shared but the shell is not. |
| 6 | The read-back is the right content in the wrong hierarchy. The number in the confirm ring has no label, the phrase "Jo bola gaya" is a small link, and nothing marks the card as one that never fades or auto-dismisses. | Technician read-back | `tech-readback-375.png` | Component has no rule for what may disappear. |
| 7 | The saved state is a list of text lines. There is no receipt timeline (saved, sent to ERP, synced) and "Office mein jaa raha hai" is plain text that looks like a footnote. | Technician saved | `tech-saved-375.png` | Receipt data exists but is shown as sentences. |
| 8 | Approval outcome and queue state contradict each other on the manager screen. After Approve the page says "Nothing is waiting for you" at the top while the approved card is still below it. | Manager after approve | `manager-empty-375.png`, `manager-afterapprove-375.png` | Two sources of state (queue length and the selected card) render at once. |
| 9 | Motion is almost absent. The stylesheets have two keyframes (`shimmer`, `mic-pulse`) and a few 0.12 to 0.15 s transitions. Cards do not enter, expand or leave. The global reduced-motion rule exists (`base.css` line 28), which is good. | All | not a screenshot | No motion tokens and no enter or exit pattern. |
| 10 | Dispatch at 375 repeats five label rows per work order and is very long. | Ops Dispatch | `ops-dispatch-375.png` | `DataTable` card mode prints every column as a labelled row. |
| 11 | Waiting for the manager shows a large green SHURU button while nothing can be done. | Technician waiting | `tech-waiting-375.png` | The action bar always shows the start action. |
| 12 | Team and Invite are clean, readable tables and forms. This is the strongest Ops screen and needs only the shell. | Ops Team | `ops-team-1280.png` | none, keep |

### Things that already match the benchmark

- Login at 375 is the best screen: dark brand panel, one product line, one card. Reuse it as the shell header (`login-375.png`).
- Approval card puts "Why you?" before "What", uses plain sentences and a limits bar (Brex banner idea already present).
- Status chips use a dot plus text, never colour alone.
- Money is tabular and the primary action is large (72 px) on the technician screens.
- Contrast of the existing tokens passes (checked in `design-language.md`).

## Measured numbers

| Item | Value | Where |
|---|---|---|
| Manager page height at 375 with one request | 1,076 px | `manager-queue-full-375.png` |
| Manager page height at 1280 | 894 px | `manager-queue-1280.png` |
| Primary action height, technician | 72 px (by token) | `tokens.css` |
| Control height, manager and Ops | 36 px (by token) | `tokens.css` |
| Keyframes in all styles | 2 | `styles/` |
| `aria-live` regions in components | none found; `role="status"` and `role="alert"` appear in 5 places | grep |
| Voice protocol partial or confidence messages | none | `voice/protocol.ts` |

Measured on the manager screen at 375 with a pending request: Approve is 309 x 52 px and Reject 309 x 44 px (24 px apart), so both meet the 44 px target in WCAG 2.2 SC 2.5.5. The menu button is 66 x 36 px, which passes the 24 px minimum (SC 2.5.8) but not 44. The "Client's limit" legend line starts 18 px above the Approve button's top edge and is 20 px tall, so the fixed bar sits over it. The spec keeps 48 px or more for approve and reject at every width and moves the decision into a sheet.

## Round 2 additions (5 Dec 2026)

Owner feedback: the first page and cards should have words that stream or scroll and cards that arrive slowly, and the colour theme and font do not look good. Evidence and fixes are in `benchmark-round2.md`.

| Rank | Gap | Where | Screenshot | Cause |
|---|---|---|---|---|
| 1 | The first page is static. Headline, card and text all appear at once, with no motion and no sign of the product working. The best voice sites open with a staged reveal and a live example. | Login | `login-375.png`, `login-1280.png` | `LoginView` has no entrance sequence and no example. |
| 2 | Cards and sheets cut in with no arrival. The stylesheets have two keyframes and 0.12 to 0.15 s transitions, and no slower tier. | Manager sheet, technician cards | `manager-queue-375.png` | No arrival tokens. |
| 3 | The palette has no identity: cool grey, corporate blue, navy header. Contrast passes, taste does not. | All | `tech-home-375.png`, `ops-live-1280.png` | One blue accent doing every job, no warm or dark counterpart. |
| 4 | Type is flat: every heading is semibold with no letter spacing, system font. `letter-spacing` appears three times in all styles. | All | `tech-ready-375.png` | No type scale for weight and tracking. |

## Round 3: screens not covered before (5 Dec 2026)

Owner request: capture and review the missing screens. Files are `docs/ux/benchmark/s-*.png`, taken at 375x812 and, for most, 768x1024 and 1280x800. Same setup as above (throwaway database, fake voice server, staged drafts). Evidence mark: Read means seen in a screenshot or read from the page text. Not verified means staged only, or not reachable here.

### Coverage

| Area | Screens captured | Files |
|---|---|---|
| Technician first run | language, mic ask, practice, mic refused (375); language (768, 1280) | `s-firstrun-*` |
| Technician home | home, menu, settings sheet, Past jobs open, past job (375, 768, 1280) | `s-tech-home-*`, `s-tech-menu-*`, `s-tech-settings-*`, `s-tech-pastjobs-*`, `s-tech-pastjob-*` |
| Technician job states | drafting basket, rejected, superseded (375, 1280); offline, reconnect (375) | `s-tech-basket-*`, `s-tech-rejected-*`, `s-tech-superseded-*`, `s-tech-offline-375`, `s-tech-reconnect-375` |
| Telugu and English | home, ready (375, 768) | `s-te-*` |
| Manager | queue, details, reject result, superseded (375, 768, 1280) | `s-mgr-*` |
| Ops | Live, Demo and safety, Dispatch, post form, assign sheet, Team, invite validation, Invited tab, filter, Disable confirm (375, most at 1280, Live/Dispatch/Team at 768) | `s-ops-*` |
| Login and access | boot error, role isolation (six combinations, 375) | `s-login-config-error-375`, `s-isolation-*` |

Not captured: a real Telugu or Hindi voice turn, a screen reader pass, the Manager and Ops dark or bright-sun themes, a real phone. The login error after a failed demo sign-in was not reproduced (the stub I used did not hit the right route), so no claim is made about it.

### Findings, ranked by what a judge or user would notice

| Rank | Finding | Where | Screenshot | Cause |
|---|---|---|---|---|
| 1 | Past saved job contradicts itself: "Done!" with a green tick, then "The repair is not finished yet", plus a START button and a live "Microphone off" strip on a job that is closed. | Technician past job | `s-tech-pastjob-375.png` | One saved layout reused for completed and authorised jobs. The "not finished" line belongs to the authorise step only. |
| 2 | Reject is one tap with no confirm and no reason. It sits 24 px under Approve. After it, the page says "Nothing is waiting for you" above the rejected card, and the card stays. | Manager | `s-mgr-queue-375.png`, `s-mgr-reject-375.png` | Same two-sources-of-state problem as gap 8, plus no reject step. Approve is protected by exact-order binding, Reject is not protected at all. |
| 3 | Rejected and superseded states are not told to the people involved. In a staged run the technician still saw "Manager dekh rahe hain" after the rejection (database showed the draft still `awaiting_approval`, the approval row `rejected`). After a supersede the manager card simply vanishes and the technician sees the new total (₹3,200 instead of ₹6,400) with no line saying the approval ended. Not verified in a live voice session: the stage had no voice session, and `cues.ts` has a `managerNo` cue, so the real flow may differ. Check before relying on it. | Technician and manager | `s-tech-rejected-375.png`, `s-tech-superseded-375.png`, `s-mgr-superseded-375.png` | No visible "approval ended, here is why" state on either side. |
| 4 | The "Language and device settings" sheet is a long list of toggles at 72 px each with a three-line paragraph under Microphone mode. "Sign out" is cut off at the bottom of the first view. The current language shows as plain text in the menu and is not a control. | Technician settings and menu | `s-tech-settings-375.png`, `s-tech-menu-375.png` | Sheet has no grouping or sticky footer. Menu shows language as a label. |
| 5 | Technician home is two identical cards and 400 px of blank page. Nothing says which job is next, and "Nothing written yet" is a yellow warning chip for a normal state. No voice affordance on the home screen. | Technician home | `s-tech-home-375.png` | Cards have no priority or time. Chip colour is the warning pair for a neutral state. |
| 6 | Basket and rejected states keep the mic off but say "Likh raha hoon" (I am writing) and "Galat? Bol do ya dabao" (wrong? say it or tap) when nothing is being heard and nothing can be tapped. | Technician basket | `s-tech-basket-375.png` | Phase text does not read the mic state. |
| 7 | Offline shows two stacked yellow bars that say nearly the same thing ("Dobara jod raha hoon", "Net nahi hai. Aapka kaam safe hai.") above a mic strip that still says "Mic band hai". No attempt count or manual retry. They disappear on reconnect with no confirmation. | Technician offline | `s-tech-offline-375.png`, `s-tech-reconnect-375.png` | Two notices for one state, no state in the mic strip. |
| 8 | Boot error is a bare page: small text top left, an outline button, no brand, no colour. It is the first thing seen on a bad connection. | Login | `s-login-config-error-375.png` | Error path skips the login shell. |
| 9 | The Ops assign sheet draws a lone empty box above the line "Supersede any active draft on this work order". The checkbox is not next to its label at 375. | Ops Dispatch | `s-ops-reassign-375.png` | Checkbox row layout breaks in the sheet. |
| 10 | Invite validation uses the browser's own bubble ("Please fill out this field"), English only, one field at a time, drawn over the next field. | Ops Team | `s-ops-invite-error-375.png` | No inline field errors. The Hindi and Telugu people on the team would see the browser language. |
| 11 | Team filter tabs wrap to two rows at 375 with unequal widths. At 768 and 1280 the person table is clean. | Ops Team | `s-ops-team-375.png`, `s-ops-filter-tech-375.png` | Segmented control does not scroll or shrink. |
| 12 | Post work order and Assign sheets are clear but cramped: labels sit against the field above, and the opener and the submit button share the same name "Post work order". | Ops Dispatch | `s-ops-postform-375.png` | No spacing between field groups. |
| 13 | Telugu screens show Romanised text ("Namaskaram", "Ee roju pani", "Inka emi raayaledu") while the language button shows తెలుగు + English. May be a decision (voice output is Romanised in the spec); if so, say it in `design-language.md` copy rules. | Technician te-en | `s-te-home-375.png` | Not verified as a decision. Check `docs/spec-v4.2.md` copy rules. |
| 14 | At 768 the technician column is about 430 px wide in the middle of a grey page, with the action bar floating inside it. Manager and Ops fill the width. | Technician at 768 | `s-te-home-768.png`, `s-tech-home-768.png` | Max width is set for 1280. |
| 15 | Role isolation works: a technician, manager or Ops user who opens another role's address is sent to their own home. Nothing says why. | All | `s-isolation-*-375.png` | Silent redirect. Low priority, a one-line notice is enough. |

### Screens that are fine

- Disable confirm: plain question, says what happens, red "Yes, disable" and a "Keep active" button (`s-ops-disable-375.png`). Use it as the pattern for Reject.
- Invited tab empty state (`s-ops-invited-375.png`), mic refused steps (`s-firstrun-mic-refused-375.png`), first-run language step (`s-firstrun-language-375.png`).
- Manager details and queue at 768 and 1280 are readable, single column.

### Tasks added to the list

24. Past job layout for closed jobs: drop the START bar and the "not finished" line, show the receipt (finding 1). S.
25. Reject step: confirm sheet with a reason chip row, then a clear "Rejected" card that leaves the queue (findings 2 and 3). M.
26. "Approval ended" notice on both sides after reject or supersede, with the reason. Needs a check against the live flow first (finding 3). S to M.
27. Settings sheet: group, sticky Sign out, shorter text (finding 4). S.
28. Technician home: next job first, neutral chip, voice entry (findings 5 and 6). S.
29. One offline notice, mic strip shows the state, retry control (finding 7). S.
30. Boot error uses the login shell (finding 8). XS.
31. Ops sheet fixes: checkbox row, field spacing, inline invite errors, scrolling filter tabs (findings 9 to 12). S.
32. Decide Telugu script versus Romanised copy and write it down (finding 13). Decision, not code.
