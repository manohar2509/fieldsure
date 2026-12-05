# Ops Overview: from tables to charts (review and design, 6 Dec 2026)

Status: phase 1 built (6 Dec 2026), web only, no change request. The owner asked for the recommended answers: Insights is a fifth tab, the Trends card and its endpoint wait until after the demo, stock bars use "what one repair may take" (each bar on its own part's scale, because parts are counted in grams and pieces), and the failed-update action reads "See in Insights". Phase 2 (trends) is not built. Measured: Overview 911 px tall at 1280 by 800 (not quite one screen), no sideways scroll at 1280, 1024, 390 and 320 px. Mockup: `docs/ux/mockups/ops-insights-v3.html` (open it in a browser). It uses the real demo figures read from `GET /v1/dashboard` on 6 Dec 2026.

Device rule: Ops is desktop first (1280 px design size, 1024 px must work), phone fully supported (`docs/ux/consistency.md`). Ops never sees a manager's note or approves anything.

## What I saw (Overview with "More figures" open)

| # | Finding | Evidence |
|---|---|---|
| 1 | The page is 1,989 px tall on a desktop and 4,631 px on a phone once the fold is open. | browser measure |
| 2 | Almost every card is a table or a sentence. Eight of the nine cards under the strip are lists of rows. A person has to read each row to learn what the picture is. | `OpsFigures.tsx` |
| 3 | The "More figures" fold hides five things, but its title ("voice, stock, repeat repairs, cancellations, value by client") shows that it is a bin of leftovers, not a grouping that means something. | `OverviewTab.tsx` |
| 4 | Numbers that should be compared are far apart. Stock is a list of eight rows with a chip each. Value by client is three sentences. Cancellations is one sentence. | screenshot |
| 5 | Nothing says which card is "now" and which is a window. Voice is 24 hours, repeats 90 days, value 30 days, cancellations 7 days, and the headings only sometimes say so. | `OpsFigures.tsx` |
| 6 | The picture the person came for, "is anything wrong right now, and how bad", is split across the strip, the attention list, the sync table and the stock table. | Overview |
| 7 | One total can mislead: Lakeview Mall has ₹5,600 authorised in 30 days against a ₹5,000 limit. The limit is per visit, so this is not a breach, but any chart that draws them together would say it is. | dashboard data |

What works and stays: the health strip, "Needs attention" as the one place with actions, the technician list, the live status, folded demo tools on Activity.

## What the server gives, and what it does not

The dashboard is a set of point-in-time figures with fixed windows. There is no daily history anywhere in it.

| Figure | Window | Shape | Good chart |
|---|---|---|---|
| Jobs by state (9 counts, total) | now | counts | horizontal bars in pipeline order |
| Waiting on a manager | now | count, oldest, 3 age bands | 3 bar histogram |
| Office sync | all time | synced, pending, failed, oldest pending, last synced, failures | one stacked bar |
| Voice | 24 hours | open sessions, sessions, reconnects, reply p50, p90, samples | range bar with median and slowest-tenth markers |
| Open pool | now | count, oldest | number with a micro bar |
| Technicians | now | state and open jobs each | one segmented bar and a chip each |
| Stock risk | now | on hand, reserved, available, what one repair may take | gauge bars (available against what one repair may take) |
| Repeat repairs | 90 days | times, days since last | one dot per replacement |
| Cancellations | 7 days | count, released, credit notes, credit note value | paired bars |
| Authorised value by client | 30 days | jobs, authorised, per-visit limit | bars of authorised value only |
| Team health | now and 7 days | active, invited, disabled, signed in 7 days, never | donut and one sentence |

What cannot be drawn today: any trend. "Decisions per day", "reply time over the week" or "authorised value per day" need a history the dashboard does not return. I will not fake one, and I will not make one up from the 200 recent events (that list is a different shape and holds only approval steps).

## Design principles

1. **One screen for "what needs me", one screen for "how are we doing".** Overview answers the first and fits a 1280 by 800 desktop with no scroll and no fold. A new Insights tab answers the second.
2. **Every card says its window** ("now", "24 hours", "7 days", "30 days", "90 days") in the same place, top right.
3. **Every card says its point in one sentence above the chart**, in the server's numbers ("All 5 requests have waited over 15 minutes."). The chart is the proof, the sentence is what to remember.
4. **A chart never draws things that cannot be compared.** Per-visit limits are not drawn against 30-day totals (finding 7). Stock is drawn against what one repair may take, which is what the server defines.
5. **Colour never carries a meaning alone.** Each state has a word or a number beside it, bars have value labels on the phone, and "out" is a word as well as an empty bar.
6. **No library.** Plain SVG and CSS, which means no new dependency, no new licence, tokens for every colour and the same bundle size.
7. **Nothing is computed that the server should decide.** Percent widths come from server counts. The browser draws, it does not judge.

## The design

### Overview (mockup screen 1): fits one screen

| Block | What changes |
|---|---|
| Health strip | Same four figures, now each with a thin bar under the number: waiting (all red when all are late), sync (green, amber, red by share), voice (reconnects against sessions), pool. A dot beside each label gives the tone, the number and words keep the meaning. |
| Needs attention | As built. "See failed updates" becomes "See in Insights" because the update table moves there. |
| Jobs by stage | Replaces "Jobs by state". Horizontal bars in pipeline order (pool, open, draft, waiting, confirmation, authorised, review, completed, cancelled), one count each. Easier to compare than one long segmented bar with a legend. |
| Technicians now | One segmented bar (idle against waiting) and one chip per person with a small bar for each open job. The table moves to People. |
| Gone | The "More figures" fold, the office updates table and the voice card. They move to Insights. |

### Insights (mockup screen 2): eight small charts and a placeholder

| Card | Window | Chart | The sentence |
|---|---|---|---|
| Manager wait | now | 3 bar histogram (under 5, 5 to 15, over 15 min) | "All 5 requests have waited over 15 minutes." |
| Office system | all time | one stacked bar with a legend | "1 failed and 2 pending, the oldest pending 31 min." The failed row (work order, tries, reason) sits under it. |
| Voice | 24 hours | range bar 0 to 3 s with median and slowest-tenth markers, then replies, sessions, reconnects | "Replies take about 2 s, 9 in 10 under 2.4 s." |
| Stock | now | gauge rows grouped Vans and Depots; an empty bar plus the word Out, or a filled bar with "available / what one repair may take" | "3 van parts are out, 5 more are below what one repair may take." |
| Authorised value | 30 days | bars of authorised value by client | "₹21,500 authorised across 16 jobs." The per-visit limits are in a note, not on the bars. |
| Repeat repairs | 90 days | one dot per replacement | "2 parts were replaced more than once on one unit." |
| Cancellations | 7 days | paired bars, released against credit notes | "3 cancelled, ₹4,400 released." |
| Team | now and 7 days | donut (active, invited, disabled) | "9 of 12 signed in this week, 2 never signed in." |
| Trends | 14 days | dashed placeholder | Phase 2, see below. It is not shown until the data exists. |

### Phone (mockup screens 3 and 4)

- Overview is two screens: the strip (2 by 2) and the attention list first, then jobs by stage. The technicians block follows.
- Insights is a single column of the same cards. Each chart is full width, labels move above the bar (stock), and long lists show five rows with "Show all 8".
- The bottom bar has five items (Overview, Jobs, People, Insights, Activity). It fits at 320 px with the labels at 11 px.

### Accessibility

Each chart is a `figure` with a caption (the sentence), an `img` role and a text label with the values, and the same numbers as a visually hidden table. Keyboard users reach the card heading and the buttons, not individual bars. No animation beyond a 200 ms fade, none with reduced motion. Colour pairs are checked in the existing contrast test.

## Phases

| Phase | What | Needs |
|---|---|---|
| 1 | Overview on one screen, the Insights tab with the eight cards, the chart components, the nav and tab bar change. Uses only today's data. | Web only. No server change, no change request. |
| 2 | The Trends card: decisions per day, median decision time, sessions and reconnects, reply time and authorised value, 14 days. | One new read-only endpoint (`GET /v1/dashboard/trends`, Ops only), so a change request, real-Postgres tests, and the owner's go. The source tables exist (`audit_log`, `live_sessions`, `operations`, `outbox`), but the daily grouping and its cost need checking first. |

## Checks when built

A positive and a negative test per chart (empty data, one row, many rows, a missing age reads "Not available", never zero); bars add up to their total; no chart draws a per-visit limit against a 30-day total; text label and hidden table match the numbers; 320, 390, 768, 1024 and 1280 px with no overflow; Overview height at 1280 by 800 under 800 px; contrast of every chart colour pair; reduced motion; a browser pass with the demo seed and with an empty database.

## Open points for the owner

1. Add the Insights tab (five header tabs, five phone tabs), or keep one Overview with the charts under the fold? I recommend the tab: Overview stays one screen.
2. Phase 2 trends: plan the endpoint now, or after the demo? It is the only part that is not web only.
3. Stock bars use "what one repair may take" as the full bar, which is what the server defines. Do Ops want a reorder level instead? None is stored, so it would be a new setting.
4. Keep the "See in Insights" wording, or send "See failed updates" straight to the failed row?
