# Manager, Ops and profile screens on the new foundation

Screenshots (2x) in this folder, taken against a local build with `make reset-demo` data and demo login: `manager-*`, `manager-sheet-*` (the approval sheet open), `ops-live-*`, `ops-dispatch-*`, `ops-team-*`, `profile-manager-*`, `profile-ops-*`, `profile-technician-*`, each at 375 and 1280 wide. No sideways scroll on any of them (`scrollWidth` equals the window width).

## What a judge sees in 30 seconds

- **Manager:** three waiting requests, oldest first, each with an age chip and a "Review, 4 reasons" badge that opens the server's own sentences ("EV-01 was replaced on WO-4525, 3 days ago", rule R06). Spend against the technician and client limits is drawn. Above them: waiting count with age bands, decided in 24 hours, median time to decide, authorised value against the limit. Below: the team with state, repeat repairs, decided history.
- **Ops:** four tiles (waiting on a manager, office system sync with the failed row and its reason, voice sessions, open pool), jobs by state, technicians now, voice health with median and slowest 1 in 10 reply time, stock risk, repeats, cancellations. The safety checks and demo reset stay in their fold.
- **Profile:** every field the server returns, with names for manager, van and depot, the manager's team and limit, and fixed "Can do / Cannot do" lines per role. Only language and phone can be changed.

## Deliberate differences from the mockups

1. **Approval detail is a sheet, not a side pane.** The card shows the flag, the request in words, the limits and the repeat history. "Review and decide" opens the `ApprovalSheet` with the full reasons, lines, the compact action timeline, the note and Approve and Reject. One layout for phone and desktop.
2. **No risk score.** The badge carries the server's severity and findings only, as in the foundation. The queue is sorted by age, not by risk.
3. **Ops tabs stay in the page** (Live, Dispatch, Team), not in the header, because header items are routes. There is no Audit tab, because there is no audit read route.
4. **No safety-check results table** on Ops. Results are not stored by the server; the buttons stay in their fold.
5. **No "this week" activity block in the profile.** The dashboard has no per-person weekly figures.
6. **Profile opens as a page (`/profile`)** from the name menu, for all roles, not as a sheet. Profile labels are English only.
7. **Authorised value** is shown against the manager's approval limit as the server gives it, which is a per-request limit. The meter label says "Your limit".
8. **Value by client** is a list, not bars: the server's cap is per visit and a 30 day total against it would look like a breach.
9. **Ops waiting on a manager** shows count and oldest age only. The server sends no money or note to Ops.

## Components changed in a backward compatible way

- `ApprovalSheet`: new optional `disabled` and `error` props.
- `UserMenu`: a Profile item, shown when a router is present (so the technician menu gets it too).
- `Api`: optional `getDashboard` and `getMe`.

## Not checked

A real phone, a real voice session, real Google sign-in, screen readers other than the accessibility tree, hi-en and te-en wording (drafts, see `native-review-list.md`).

## Figures the endpoint does not give

Per-person weekly activity, an audit trail, stored safety-check results, cost per workflow, a reorder level for stock, the manager's name and warehouse names on the approval item (the card uses the dashboard team for names and shows the warehouse id), a weekly (not per request) approval limit.
