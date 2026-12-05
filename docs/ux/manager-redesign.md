# Manager screens: review and plan (5 Dec 2026)

Status: proposal. Nothing is built. Mockup: `docs/ux/mockups/manager-v2.html` (phone and desktop, every state). It builds on `manager-and-ops-ux.md` section 1 (4 Dec), which is still right on the problems it names; this file adds what the current screen looks like after the dashboard work and gives the structure.

## Summary

The manager page does five jobs on one page: decide, see figures, see the team, watch repeat repairs, read history. On a 390 px phone it is about five screens tall and the decision is below four figure tiles. Each request is explained three times (queue card, expanded reasons, decision sheet). The decision sheet leads with an agent log and shows ids, rule codes and a hash. Proposal: three tabs (Approvals, Team, History), a compact queue, one decision page with the amount first, reject reasons, and an explicit "order changed" state.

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

Phone: bottom tab bar with a count badge on Approvals. Desktop: tabs in the ink header, list on the left, detail on the right, no modal sheet.

## The decision page, in reading order

1. Who, where, how long: "Sunrise Hospital · Ravi · VRF-02 · now".
2. How much: the amount, and in one sentence how far over which limit. One meter for both limits.
3. Why it needs you: the server's findings in words, each with a mark. No rule codes.
4. What is on the order: part, quantity, who pays, where from, amount per line.
5. What the agent did: folded.
6. Safety line in small type.
7. Pinned action bar: Approve with the amount on it (the only filled button), a gap, Reject (outlined red).

Reject opens a sheet with four quick reasons (quantity too high, use another part, check the job first, talk to the customer) and an optional line. The text goes into the decision note, which the technician now sees (change request 28).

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

## Open points for the owner

1. Who computes "₹3,400 over the limit": a browser subtraction of two server figures, or a server field? Recommendation: the server field, to keep the "browser computes no money" rule clean.
2. Is Approve indigo (one action colour, as on the technician screens) or green (go)? Mockup uses indigo. Green stays for status only.
3. Keep "Customer said no" under History, or show it as a small notice on Approvals?
4. Reject reasons wording (and the Hindi and Telugu versions) need a native reader.

## Implementation order (after approval)

1. Tokens and the shared ink header for manager (reuse the technician shell classes).
2. Approvals: summary line, queue rows, detail page, action bar, reject sheet, changed and decided states.
3. Desktop split view.
4. Team tab, History tab (move today's widgets and tables).
5. Change request for `warehouse_kind` if approved, then friendly source names.
6. Tests: a positive and a negative for each state (changed, decided, offline, empty, rejected with reason, Ops never sees the note), widths 320 to 1280, three languages, contrast, reduced motion.
7. Walk it end to end on a local Core with the same scripts used for the technician screens.

## Checks to run when built

Same bar as the technician work: web lint, type check, build and tests; the Python suite when the API changes; a browser pass on a 390 px phone and a 1280 px desktop for every state above; no horizontal overflow at 320; Hindi and Telugu strings present for every new key.
