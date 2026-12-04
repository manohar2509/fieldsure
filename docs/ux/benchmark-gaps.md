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
