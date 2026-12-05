# Ops portal: review and plan (5 Dec 2026)

Status: built on branch `codex/opening-page` (5 Dec 2026), after the owner took the recommendations below. Same method as the technician and manager work: review, plan, owner decides, then build and test end to end.

## Device rule

Ops is desktop first (1280 px design size, 1024 px must work). The phone is fully supported, never a cut-down view. Type, colour, shape and placement follow `docs/ux/consistency.md`.

Role rule from `AGENTS.md` stays: Ops never sees `/manager`, never approves a repair, and never sees a manager's rejection note (change request 29).

## What I saw (local Core, Ops Desk, 1280 px and 390 px, all three tabs)

| # | Finding | Where |
|---|---|---|
| 1 | The Live tab is 12 cards stacked in one scroll: about 2,000 px on a desktop and over 4,000 px on a phone. Nothing says what to look at first. | `screens/Ops.tsx`, `components/ops/OpsFigures.tsx` |
| 2 | The four alert tiles (waiting on a manager, office sync, voice, open pool) are not links. "1 failed" does not take you to the failed row. | `OpsFigures.tsx` |
| 3 | The same facts appear twice: "Technicians now" and "Team health" and the Team tab; "Voice health" and "Reply time". | Live and Team tabs |
| 4 | Two cards are a single sentence each (Cancellations, Team health) but take a full card. Jobs by state leaves a large empty space beside Technicians now. | Live tab |
| 5 | "What is happening" is empty on load. It only fills with events that arrive while the page is open. | `Ops.tsx` |
| 6 | "Job and draft" lists 9 jobs, but there are 35. The detail of the chosen job opens at the very bottom, below the fold, so a click seems to do nothing. | `Ops.tsx` |
| 7 | Dispatch is one 35-row table with no search, filter or paging. "Assigned and active (32)" includes completed and cancelled jobs. "Tech cap" repeats ₹3,000 on every row. | `OpsDispatchPanel.tsx` |
| 8 | Raw ids and version codes are shown to people: "Ravi (T-17)", "Priya (M-03)", "V-17", "open · v1". | Dispatch, Team |
| 9 | Team has three views of one list: the table, "Reporting teams" (with a second manager dropdown per technician), and an invite form that is always open on the side. The Details column mixes language, van and manager in one string. | `OpsTeamPanel.tsx` |
| 10 | Headings are inconsistent: card titles are 20 px in some places and 17 px in others, and the empty state title is a 17 px heading. | `ops.css`, `OpsFigures.tsx` |
| 11 | Navigation differs from Manager: Ops has one header link ("Operations") and a pill switch inside the page. Manager has real tabs in the header and a bottom bar on a phone. | `App.tsx` |
| 12 | Demo and safety checks hide in a fold at the bottom of the Live tab. | `Ops.tsx` |

What works and stays: the live status dot, the sync failure table with a reason, the stack-to-cards tables on a phone, no horizontal scroll at 320 px, the reset confirmation sheet.

## What an Ops person needs to answer

1. What needs me right now? (a failed sync, a manager who has not answered, stock that is out, jobs nobody has claimed)
2. Is the system healthy? (office system sync, voice sessions, reply time)
3. Where is each job and each person? (find one, act on it)
4. Who can sign in, and who reports to whom? (invite, disable, assign)

The screen is organised around those four questions, one tab each.

## Structure

Header tabs, the same pattern as Manager. Routes `/ops`, `/ops/jobs`, `/ops/people`, `/ops/activity`. On a phone the tabs move to a bottom bar (four items fit).

| Tab | Question | Content |
|---|---|---|
| Overview | What needs me, is it healthy | Attention list, four health tiles, jobs by state, team now, a collapsed "Watch" area (stock, repeats, cancellations, value by client) |
| Jobs | Where is each job | Open pool first, then a searchable, filterable table, job detail in a side panel, Post work order |
| People | Who can sign in, who reports to whom | One table, role chips, search, invite in a sheet, grouped by manager view |
| Activity | What just happened, how fast | Event list, reply time, demo and safety tools |

### Overview

```text
Operations                                        Live updates: connected
+-----------------+-----------------+----------------+----------------+
| Waiting manager | Office sync     | Voice          | Open pool      |
| 4  oldest 23 min| 1 failed        | 4 sessions     | 3  oldest 1 day|
| (opens Jobs)    | (opens failed)  | reply 2.0 s    | (opens pool)   |
+-----------------+-----------------+----------------+----------------+
Needs attention                           Jobs by state        (35 jobs)
 1 Office sync failed WO-4526, 5 tries    [ bar ]
   Fake ERP 503. Retries used up. [Open]  legend in two columns
 2 Priya has 4 requests waiting, 23 min
 3 Stock out: Pressure transducer, Van 17  Team now
 4 3 jobs nobody has claimed [Assign]      Ravi   On a call     3 jobs
                                           Asha   Waiting       5 jobs
> Watch (stock, repeat repairs, cancellations, value by client)   folded
```

- The tiles keep today's colours (red for failed, amber for waiting) and become links.
- "Needs attention" is a ranked list built from figures the page already loads. Order: failed sync, manager waiting over 15 min, stock out for a part with an open request, unclaimed jobs. Empty state: "Nothing needs you."
- Team health (one sentence) moves to People. Voice health and reply time become one Voice tile with a small detail row.
- Stock, repeat repairs, cancellations and value by client stay available but folded under "Watch", because they are reference, not action.

### Jobs

- Top: Post work order (the one indigo button), then the Open pool with Assign on each row.
- Table: work order, client and unit, technician (name only), status (plain words: Open, Authorised, Completed), priority, action. Drop the "Tech cap" column and the version text.
- Filters: status chips (Active is the default, so completed and cancelled jobs are hidden until asked), technician, client, search by work order or unit. Paging at 25 rows.
- Row click opens a side panel on desktop and a full screen with a back button on a phone: job facts, draft, receipt, action timeline, service report. This replaces the "Job and draft" card at the bottom of Live.

### People

- One table: name and email, role, status, language, manager, van, action. Role chips, search, status filter.
- Invite person is a button that opens a sheet. The result ("Account created", copy link, resend) shows in the same sheet.
- Reporting teams becomes a toggle "By manager" over the same data, with the manager's limit as a heading. One dropdown per technician, shown once.
- Names, not ids, everywhere a person reads. Ids stay in the accessible name only where a test or a screen reader needs them.
- Disable and Reactivate keep a confirmation; Disable is the red outline style used for Reject.

### Activity

- Event list with the work order filter and search (today's table), reply time chart, then "Demo and safety checks" as a clearly marked section with the reset button in a danger area.

## Consistency rules (taken from `docs/ux/consistency.md`)

| Thing | Rule |
|---|---|
| Page title | One h1, 24 px, as on the other roles. "Operations" is dropped from the page body when the header tab names the page; the h1 stays for screen readers. |
| Card title | 17 px, semibold, everywhere. Section heading above a group of cards: 20 px. |
| Labels | 12 px, upper case, muted. |
| Numbers | Tabular figures, rupees through `formatRupees`. |
| Primary action | Indigo filled, one per area. Destructive: red outline. |
| Status | One chip component with a dot and a word, never colour alone. |
| Tables | Same `DataTable`; below 640 px they become cards. Row height and padding the same as History on Manager. |
| Empty and error states | One `EmptyState` and one retry pattern with plain sentences. |
| Spacing | Page padding 32 px at 1280 px, 16 px on a phone; card gap 16 px. |

## What needs a code change and what does not

| Item | Kind | Notes |
|---|---|---|
| Routes, header tabs, phone tab bar | Web only | Reuse the manager shell and `ManagerTabBar` pattern. |
| Attention list, clickable tiles | Web only | Built from `GET /v1/dashboard` figures already loaded. |
| Jobs filters, paging, side panel | Web only | `GET /v1/jobs` returns all jobs; filter and page in the browser. Revisit if the list grows past a few hundred. |
| People table, invite sheet | Web only | Same endpoints as today. |
| Event list that is full on load | Needs a decision | Today events only exist while the page is open. A recent-events read endpoint would be a change to `docs/api.md`, so a change request. Without it the list says "Shows events from when you opened this page." |
| Per-person names instead of ids | Web only | Names are in the data already. |

## Decisions and what was built

1. Recent events on load: added `GET /v1/admin/events` (change request 31). It returns approval, completion, credit note and cancellation steps, newest first, and never the manager's note. The Activity list shows them first, with the day, and puts live events above.
2. Demo and safety tools: kept under Activity, in a fold.
3. Jobs shows active jobs by default. Completed and cancelled jobs sit under their own filter.
4. Attention order as proposed: failed update, manager waiting over 15 minutes, stock that is out, jobs nobody has claimed.

Differences from the plan, and why:

- "Stock out" counts any part that is out in a van or depot. The server does not say which parts have an open request, so the page does not claim it.
- The open pool is its own card above the Jobs table, and the table shows assigned jobs only. The tile for "waiting on a manager" is not a link, because Ops cannot act on it.
- Jobs are filtered and paged in the browser: 25 rows, 10 on a phone.
- Ops text is English only, as before. The Hindi and Telugu wording pass covers the technician and manager screens.
- Not built: server-side paging of jobs, an Ops view of a manager's decision reasons (Ops must not see them), push alerts.

## Implementation order (after approval)

1. Routes and shell: `/ops/*`, header tabs, phone bottom bar, heading and spacing tokens.
2. Overview: clickable tiles, attention list, merged Voice tile, jobs by state and team now, folded Watch area.
3. Jobs: open pool, filters, paging, side panel and phone detail screen.
4. People: single table, invite sheet, by-manager view, confirmations.
5. Activity: event list, reply time, demo tools.
6. Remove the old cards and dead copy keys; update `docs/runbook.md` Ops section and `docs/HANDOVER.md`.
7. Tests: a positive and a negative per state (failed sync link, empty attention, filters, paging, disable confirmation, Ops never sees a manager note), three languages, widths 320 to 1280.
8. Walk it end to end on a local Core with the same scripts used for the manager work.

## Checks to run when built

Web lint, type check, build and tests; the Python suite if an endpoint changes; a browser pass at 320, 390, 768, 1024 and 1280 px for every tab and state; no horizontal overflow; Hindi and Telugu strings for every new key.

## Overview, second pass (5 Dec 2026)

Review of the first build: 1,350 px tall on a desktop and 3,353 px on a phone, 13 cards. The same fact showed up to three times (failed sync in a tile, the attention list and the updates table; the open pool and the manager wait in a tile and the list; voice in a tile and a card), and three solid red, amber and yellow tiles looked alarming before anything was read.

Changes:

- The four tiles became a quiet health strip: one row, a small status dot, the figure and one line. The label is the link where there is somewhere to go (sync only when something failed, the pool only when jobs are unclaimed, voice always).
- "Needs attention" is the first card and the only place with actions.
- The office system updates card only shows when something is pending or failed.
- Superseded on 6 Dec 2026 by `docs/ux/ops-insights-redesign.md`: the "More figures" fold is gone and its cards are charts on the Insights tab. Before that, voice health moved into a folded "More figures" area with stock, repeat repairs, cancellations and value by client. Links that point at it open it first.
- Technicians now shows 5 rows (3 cards on a phone) with "Show all"; the card links to People.
- The jobs by state legend uses two columns on a phone.

Result: 1,089 px on a desktop (down 19%) and 2,453 px on a phone (down 27%).
