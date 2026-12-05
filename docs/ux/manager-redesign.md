# Manager screens: review and plan (5 Dec 2026)

Status: proposal, revised the same day. Nothing is built. Mockup: `docs/ux/mockups/manager-v3.html` (desktop first at 1280 and 1024, then the phone). v2 was phone first; that was wrong for the product and is replaced. It builds on `manager-and-ops-ux.md` section 1 (4 Dec), which is still right on the problems it names; this file adds what the current screen looks like after the dashboard work and gives the structure.

## Device rule (decided in review, 5 Dec 2026)

Technician: phone first. Manager and Ops: desktop first, with 1280 px as the design size and 1024 px required to work. Phone and tablet are fully supported for both, never a cut-down view, because approvals also happen away from the desk. Width changes the layout only; the content, the order of reading and the safety rules stay the same. (The "manager on a second phone" in `spec-v4.2.md` is the hackathon demo script, not the product rule.)

| Width | Layout |
|---|---|
| 1100 and up | List (360 px) and request side by side; Context card beside the order; decision bar pinned under the request |
| 640 to 1099 | Same split with a narrower list (rows drop the reason chips); Context moves under the order |
| under 640 | One column: list, then request on its own screen with a pinned action bar; bottom tab bar |

Desktop extras: J and K move through the list, Enter opens, the oldest request opens on arrival, tables for Team and History, no bulk approve (each approval is bound to one exact order, so it stays one click per decision). Ops follows the same rule in its own review.

## Summary

The manager page does five jobs on one page: decide, see figures, see the team, watch repeat repairs, read history. On a 390 px phone it is about five screens tall and the decision is below four figure tiles. Each request is explained three times (queue card, expanded reasons, decision sheet). The decision sheet leads with an agent log and shows ids, rule codes and a hash. Proposal (desktop first): three tabs (Approvals, Team, History), a compact queue, one decision page with the amount first, reject reasons, and an explicit "order changed" state.

## What I saw (local Core, Priya, 4 waiting requests)

| # | Finding | Where |
|---|---|---|
| 1 | Four figure tiles come before the queue. "Authorised, 7 days" prints "₹7,600" and "Your limit" twice. | `ManagerWidgets` in `screens/Manager.tsx` |
| 2 | Each queue card has a limit meter, a "Review, N reasons" button that expands, and a "Review and decide" button. The sheet then shows the reasons and the limits again. | `ApprovalSummary`, `ApprovalDecision` |
| 3 | The sheet reads: why, what, "What the agent did" (millisecond times, "Server decided", "Person"), limits, note, buttons. The amount and the buttons are far apart. | `ApprovalSheet` |
| 4 | Raw words: "DEPOT-MADHAPUR", "V-17", "Rule: R06", "v1 8f40cbf7". A covered line shows "covered" with no amount; a charged line shows only the amount. | decision sheet |
| 5 | Approve (green) and Reject (outlined) sit side by side. A no has only a free note. | action bar |
| 6 | "Your team" shows "Waiting on you" for every technician, with employee ids. | team table |
| 7 | Repeat repairs, a decided table (8 rows, dates, notes) and "Customer said no" sit under the queue, so the page is about 2,000 px tall on a desktop. | page |
| 8 | Header has a single tab, "Approvals", though the page holds figures, team and history. | `AppShell` |
| 9 | From the 4 Dec review, still open: after the technician changes the order, the open card can keep an "approved" line. | review M-P0-3 |

Already good and kept: the page title shows the count "(4) Needs your OK", reasons come from server codes, the safety line "You approve exactly this order", version and hash are sent with the decision but not the point of the screen, and tables stack below 640 px.

## Structure

| Tab | Job | Contents |
|---|---|---|
| Approvals (default) | Decide | One summary line (waiting, oldest). Queue rows, oldest first. Detail page (phone) or right pane (desktop). |
| Team | See who has work waiting | One row per technician: name, open jobs, waiting count and amount, or "Nothing waiting". Tap shows their requests. |
| History | Look back | Three small figures (median time, decisions, authorised against limit). Decided list with filter. Repeat repairs. Customer said no. |

Desktop: tabs in the ink header, list on the left, request on the right, no modal sheet; Team and History are tables. Phone: bottom tab bar with a count badge on Approvals.

## The decision page, in reading order (same on every width)

1. Who, where, how long: "Sunrise Hospital · Ravi · VRF-02 · now".
2. How much: the amount, and in one sentence how far over which limit. One meter for both limits.
3. Why it needs you: the server's findings in words, each with a mark. No rule codes.
4. What is on the order: part, quantity, who pays, where from, amount per line.
5. What the agent did: folded.
6. Safety line in small type.
7. Pinned action bar: Approve with the amount on it (the only filled button), a gap, Reject (outlined red).

Reject opens a dialog (desktop) or a bottom sheet (phone) with four quick reasons (quantity too high, use another part, check the job first, talk to the customer) and an optional line. The text goes into the decision note, which the technician now sees (change request 29).

States: order changed while open (old card struck, cannot approve, one button to the new request), decided (short result and "Next request"), empty queue, offline ("Do not decide yet", buttons disabled), a request that was already decided elsewhere.

## What needs a code change and what does not

| Item | Kind | Notes |
|---|---|---|
| Tabs, compact queue, detail page, desktop split | Web only | Reuses `GET /v1/approvals`, `GET /v1/dashboard`. |
| Amount over limit sentence, one meter | Web only | Figures already in the approval item; display only, no money maths beyond a subtraction for a sentence, which the server should supply if a test shows drift (open point 1). |
| Reject reasons, "order changed" state | Web only | Uses the existing `note`. |
| Friendly source names (van, depot, ordering) | Small read-only API addition | The approval item has the warehouse id, not its kind. Add `warehouse_kind` to the item's lines (frozen file `contracts.py`/`docs/api.md`, so a change request). |
| Alert on a new request (sound, vibration) | Web only, page must be open | Push with the screen off needs a service worker: not in this round. |
| "Ask the technician" | New message path | Not in this round; the button stays out. |

## Decisions and what was built (5 Dec 2026)

1. Over-limit figure: the server supplies it (`caps.over_tech_paise`, `caps.over_client_paise`). The browser subtracts nothing. Change request 30.
2. Approve is indigo, the one action colour. Green stays for status.
3. "Customer said no" is a filter under History, not a notice on Approvals.
4. Reject reasons (Quantity too high, Use another part, Check the job first, Talk to the customer) go to the technician as the note, with the manager's own words after a dot. The Hindi and Telugu wording needs a native reader.
5. Source names (van, depot, ordering) come from `warehouse_kind` on the approval lines (change request 30).

Differences from the mockup `docs/ux/mockups/manager-v3.html`, because the data does not exist:

- The Team table has four columns: open jobs, waiting for you (count and amount), oldest waiting, and a link to that technician's requests. "Their limit" and "Authorised 7 days" per technician are not in `GET /v1/dashboard`, so they are not shown.
- There is no "Live" chip in the header. The page says "No connection. Do not decide yet." and blocks the buttons when the stream is down.
- Not built: tap to pick a stock source, "Ask the technician", push alerts with the screen off.

## Implementation order (after approval)

1. Tokens and the shared ink header for manager (reuse the technician shell classes).
2. Approvals: summary line, queue rows, detail page, action bar, reject sheet, changed and decided states.
3. Phone and 1024 px layouts, checked at 320, 390, 768, 1024, 1280 and 1440.
4. Team tab, History tab (move today's widgets and tables).
5. Change request for `warehouse_kind` if approved, then friendly source names.
6. Tests: a positive and a negative for each state (changed, decided, offline, empty, rejected with reason, Ops never sees the note), widths 320 to 1280, three languages, contrast, reduced motion.
7. Walk it end to end on a local Core with the same scripts used for the technician screens.

## Checks to run when built

Same bar as the technician work: web lint, type check, build and tests; the Python suite when the API changes; a browser pass on a 390 px phone and a 1280 px desktop for every state above; no horizontal overflow at 320; Hindi and Telugu strings present for every new key.
