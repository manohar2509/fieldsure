# UI retrospective: why the web app reads as a hackathon project

Date: 4 Dec 2026. Branch start: the UX Release 1 integration. Scope: every user-facing screen in `apps/web`.

Method: the stack ran on a private database (`ui_enterprise` on the compose Postgres, seeded with `services.core.db.seed`), Core with demo login on port 8231, Vite on port 5290. Each screen was opened in the built-in browser as Ravi (technician), Priya (manager) and Ops Desk at 375x812, 768x1024, 1280x800 and 1440x900. A small script measured every button, input, table, card and horizontal overflow. Real microphone capture is blocked in that pane, so the voice path was walked with tap paths and with Core states staged through the tool workflows (pending approval, read-back armed, saved). Numbers below are measured, not estimated. Screenshots are described, not committed.

## Root causes (the short version)

| # | Root cause | Where | Effect |
|---|---|---|---|
| 1 | One global scale made for gloves: `font-size: 18px` on `:root`, `button, select, input { min-height: 3.5rem }` (63 px), `button.primary { min-height: 4.5rem }` (81 px), 1 rem card padding and 1 rem card margin | `src/styles.css` lines 29, 140, 147, 156 | Every control on every screen is glove sized. Manager and ops screens, which are used with a mouse or a thumb at a desk, look like a toddler app. |
| 2 | No design tokens beyond ten colours: no type scale, no spacing scale (raw `0.375rem`, `0.75rem`, `8px`, `12px`, `56px` mixed), no radius or elevation tokens, no semantic colour set | `styles.css` `:root` | Components drift apart. Sizes mix rem and px (`.tabs .tab { min-height: 56px }` next to `3.5rem`). |
| 3 | Everything is a bordered white box. Borders use `--line-soft` on every card, every basket line, every job; there is no shadow, no surface level, no hairline table style | `.card`, `.basket-line`, `.job-card`, `.job`, `.sheet` | Flat boxes inside boxes (a `.card` containing bordered buttons containing text) reads as a wireframe. |
| 4 | Default browser look leaks through: native `<select>` at 63 px height but at the browser's 13 px font (no `font: inherit` on `select`), native checkboxes used as switches, `<details>` with the default triangle, `<code>` in the default monospace | `styles.css`, `MenuSheet.tsx`, `LoginView.tsx`, `Ops.tsx` | Form controls look unstyled and mismatched next to the buttons. |
| 5 | Tables are plain `<table>` with no responsive rule at all | `OpsTeamPanel.tsx`, `Ops.tsx`, `JobPanel.tsx`, `DraftCard.tsx` | The six-column Team table is 659 px wide inside a 339 px card at 375. |
| 6 | Grid children have no `min-width: 0`, so a wide table or `<code>` pushes the column and then the layout viewport wider than the phone | `.two-column` in `Ops.tsx` | Ops Live widens the layout viewport (406 px at a 375 px phone). Content is clipped and the page pans sideways. |
| 7 | The app shell is one flat strip: title, one nav link, a pill and a button, all 63 px tall, wrapping to two rows below about 500 px. One role means one nav link, so the "navigation" is a single underlined word | `App.tsx`, `.top`, `nav a` | The header wastes 130 px on a phone and carries no information. |
| 8 | Layout is chosen by screen width, not by content: `main.manager` is two equal columns from 60 rem even when the left column is empty | `Manager.tsx`, `.manager` | At 1280 the left half is blank text and the card sits at the right edge. |
| 9 | Font stack is `system-ui, -apple-system, "Segoe UI", "Noto Sans"...` with no numeric rules: money and quantities are not tabular outside `.num` cells; `h1..h3` are 22, 20, 18 px (a 1.1 ratio), so hierarchy is carried by bold alone | `styles.css` | Looks like default HTML. |

## Screen by screen

### Login (all widths)

- 375: the card is 339 px wide; four demo buttons are 63 px tall in a ragged flow (three on a row, "Ops Desk" alone on the second row). The page below the card is empty for 480 px. The header says "FieldSure" only.
- 768 and above: the card stretches to the full 72 rem `main` width (about 700 px at 768, 1150 px at 1440) with the buttons left aligned and the rest blank; there is no centred narrow sign-in panel.
- Native `<details>` triangle and "For demos and tests only." in muted text inside the card; no brand mark, no product line, no separation of the sign-in action from the demo helper.

### Technician first run (375)

- Three language buttons are 339x81 px, full width, with 18 px base text and a 2 px bright border, stacked with a 480 px empty area below. Heading "Namaste Ravi" is 20 px bold in the top left corner.
- Mic permission step: one 81 px full-width action pinned at the bottom; the paragraph is at the top and the middle 430 px is empty. Denied state shows three numbered steps as plain text and two full-width buttons (81 and 63 px).

### Technician home (375, 768, 1280, 1440)

- Job cards are 339x138 and 339x112 px. Client name renders as a blue link-looking text (button colour leaks), the serial number is blue, the third line is grey. Three lines of text in a 6 rem box with a 1 px border: the card is bigger than its job.
- "Purane kaam (1)" is a 63 px summary with the default triangle removed by flex, so it does not look tappable.
- Header: title "Namaste Ravi" with a 63x63 menu button boxed in an outline, an `h1` at 20 px. The tech column is capped at 34 rem (544 px) and centred: at 1280 and 1440 the technician screen floats in a 544 px strip with 450 px of empty background each side, and the header is a separate white strip of the same width. This is correct for a phone but looks accidental on a desktop browser (used for demos and on tablets).

### Technician job screen: waiting, ready, basket, read-back, saved (375)

- Header: two 63x63 outlined icon buttons, a title that truncates ("Sunrise Hospita...") and a two-line subtitle ("VRF-02 · Job WO-44..." also truncates) plus a status line. The header is 104 px tall: 13% of the screen is a truncated label.
- Ready: a 7 rem mic ring with an emoji, `h2` "Boliye", a 20 px example phrase, then grey text. The primary SHURU button is 339x81, correct, but the page has no middle structure.
- Read-back: the "Bolo: HAAN CONFIRM" phrase box is a 3 px dashed border with a 4 rem ring; the phrase is 24 px and wraps onto two lines inside the box. The whole box takes 190 px of 812. The CONFIRM tap action sits under a "Jo bola gaya" 63 px summary: two stacked bordered full-width controls with nearly the same visual weight (outlined 3 px green).
- Saved: a 4 rem tick, a heading, a bold line, a total, three more lines of text, a 102x63 "Details" button, then the action bar holds two full width buttons (63 px and 81 px). The two buttons are stacked with equal width so the secondary SHURU competes with the primary AGLA KAAM.
- Menu sheet (375): the sheet covers 85% of the screen. Language buttons are 310x63 each (189 px for three), four native checkboxes at 36x36 used as switches, a 339x63 sign out. Fieldset border with a legend ("Bhasha") floating on the border. Checkbox plus label rows read as a form from 2005.

### Technician at 768 and wider

- Same column, capped at 544 px and centred. The pinned action bar is capped likewise. No wasted behaviour, but it is visually a phone mock in a blank page. Decision: keep a phone width column below 640 px, but on wider screens place it on a neutral surface with a visible container so it reads as intended.

### Manager (Priya)

- 375: header wraps to two rows (title and one link on row one, the "Priya · manager" pill and a 113x63 Sign out button on row two): 122 px used. The card title "T-17 needs this" is 18 px bold, then body text at 18 px, so title and body are almost the same size. Full page height is 1517 px: APPROVE (301x81) is at y 1050 and Reject (301x63) at y 1160, so a manager on a phone scrolls two screens to the decision. The cap bar is 16 px high with 4 px marks and two grey lines of text for the two limits below it, not next to the marks they describe. Details summary 301x63 for a hash line.
- 768: card is 732x1103 px full width, text lines 18 px across 700 px (a 110 character measure). APPROVE is 694x81.
- 1280 and 1440: two equal columns of 613 px. The left column holds the "Needs your OK (1)" heading and a paragraph and then nothing for 1000 px; the card is in the right column at x 649. The decision is at y 1030 of a 800 px viewport: below the fold. Queue list appears only when there are two or more items, so with one item the left column is pure whitespace. The sticky position of the decision is not handled.
- A superseded card is the same card with a dashed border and 0.65 opacity, with "See new" as an 81 px green primary button. Nothing marks the old content as struck.
- Empty state: the heading "Needs your OK (0)" and the line "Nothing waiting" in one paragraph, no icon, no hint of what happens next.

### Ops: Live tab

- 1280: two equal columns. Left "What is happening" holds a status line, then a table (Time, What happened, Work order, Trace id) of 609 px. Right "Job and draft" holds three 609x98 job buttons stacked, then a heading "Safety checks" (the heading sits 4 px under the last job card because `h3` has no top margin and the button has none), then four 63 px buttons of different widths (268, 221, 279, 262 px) each followed by a muted description, then "Reset demo data" 183x63. The right column is 1100 px tall, the left is 250 px: unbalanced columns. The page is 1179 px tall.
- 375: a layout overflow. With trace rows present the layout viewport grows from 375 to 406 px; the Trace id column is clipped at the right edge, the "What happened" cell wraps to seven lines ("The read-back started and the confirm window opened" at 18 px), the time `03:08:35.215` takes 88 px. Job buttons become 388 px wide, wider than the phone.
- After selecting a job (375): the job panel, a stock table and a draft table each add a 377 px wide table inside a 339 px card; the layout viewport grows to 433 px (an 85 px sideways pan). The full page is 2757 px.
- Safety check buttons are destructive-looking test triggers sitting at the same weight as normal buttons; the demo reset is the same blue family as everything else, only different by outline.
- "Live updates: connected" is plain text, not a status indicator.
- Duplicated labels: "Job and draft", "Jobs", "Draft for WO-4412" and the draft phase chip repeat the same phase twice (list item says "Manager review pending · v1", the card repeats "Manager review pending" as a chip).

### Ops: Team tab

- 375: layout viewport grows to 696 px. The users table has six columns and measures 659 px inside a 339 px card, that is 320 px of sideways overflow. Invite form: every field is a 301x63 box (text inputs, selects), stacked, so the form alone is 1000 px tall; select text is about 13 px beside 18 px labels. Assign list: each open job row holds a 155 px select and a 101 px button that wrap awkwardly.
- 1280: `.field-grid` uses `repeat(auto-fit, minmax(180px, 1fr))` so five fields spread across 1100 px as five fat boxes, then the submit button sits left under them. The users table has rows with two buttons ("Copy invite", "Disable") each 63 px high, so every row is 80 px tall. The "Status" column shows the raw enum ("active", "invited"). The "Details" column mixes language code ("hi-en"), van id, and "Limit Rs 5000" formatted without grouping.
- "Team" tab has a card inside a tabpanel with an `h2` "Team" repeating the tab label.
- The disable confirmation is a bottom sheet capped at 34 rem and left at the bottom of a wide desktop screen: a mobile sheet reused as a desktop dialog.

### Cross-cutting

- Focus ring: 3 px orange offset ring, good, keep it.
- Bright-sun theme: pure black on white, 2 px borders. Works for contrast but is the only theme variable set: the default theme has no equivalent system, so bright sun doubles the visual problem (everything black outlined).
- No toast or inline status pattern: ops notices are a muted `<p>` above the form; errors are red text with no icon.
- No skeleton or loading state; "Restoring your session" is a muted line.
- Hindi and Telugu text falls back to `Noto Sans` names that do not exist on iOS or Windows; fallback comes from the OS and metrics differ (Telugu glyphs sit lower than Latin, which makes 63 px buttons look off centre).

## Why it reads as a hackathon project (the list the owner asked for)

1. Colour: one saturated blue (`#0a4f96`) for every action, a heavy green (`#09602a`) for go, and white boxes on `#f4f6f8`. There are no neutral surface levels, so hierarchy has to be made with borders.
2. Type: 18 px base, 20/22 px headings, no weights beyond 400 and 700, no tabular numbers except in `.num` cells, default `<select>` and `<code>` fonts.
3. Spacing: values chosen per rule (6, 8, 12, 16, 18, 24 px, 0.375rem, 0.75rem) with no scale; cards use a margin and a padding of the same size, so gaps double.
4. Borders and shadows: 1 px or 2 px borders everywhere, zero shadows, dashed borders for emphasis.
5. Density: 63 px rows for everything, so a manager sees about five rows per screen.
6. Inconsistent components: four different "card" implementations (`.card`, `.job-card`, `.job`, `.basket-line`), three button heights (56, 63, 81 px), outlined, filled and "outlined go" variants chosen per screen, chips used once.

## Controls and boxes larger than their job

| Element | Measured | Needed |
|---|---|---|
| Manager and ops Sign out | 113x63 | 32 px tall text button in a user menu |
| Nav link "Ops" / "Manager" | 44x63 | one tab bar item, 40 px |
| Ops tabs Live / Team | 96x56 | segmented control, 36 px |
| Ops safety check buttons | 63 px tall x 221 to 279 | 32 px |
| Reset demo data | 183x63 | 32 px, destructive style, behind a confirmation |
| Team table row buttons | 106x63 each | 28 px quiet buttons, one row action menu |
| Invite form fields | 301x63 | 36 px, in a 2 or 3 column grid |
| Job rows in ops | 609x98 | one 44 px table row |
| Login demo buttons | 63 px | 40 px |
| Manager APPROVE | 301x81 | 56 px sticky bottom bar on phone, 44 px on desktop |
| Manager Reject | 301x63 | 44 px |
| Details summaries | 63 px | 32 px |
| Tech menu sheet switches | 36x36 checkbox, 63 px rows | 44 px row with a real switch |
| Tech job card | 339x138 | 88 px |

Technician primary actions (SHURU, CONFIRM, AGLA KAAM, tap confirm) at 81 px are right and stay; at least 72 px.

## Tables and grids that do not collapse

| Table | Columns | Width at 375 | Container |
|---|---|---|---|
| Team users (`OpsTeamPanel`) | 6 | 659 px | 339 px: 320 px overflow, layout viewport 696 px |
| Live trace (`Ops`) | 4 | 388 px, clipped | 339 px: layout viewport 406 px, trace id clipped |
| Stock (`JobPanel`) | 3 | 377 px | 339 px: viewport 433 px |
| Draft (`DraftCard`) | 4 | 377 px | 339 px: viewport 433 px |

Fix: one `DataTable` component. At or above 640 px it is a real table with a sticky header; below it every row is a stacked card of label and value pairs, with the row action as a full width button group. No `overflow-x`.

## Awkward manager and ops placements

1. Manager at desktop: left column empty, card pushed right; decision below the fold at 800 px high.
2. Manager at phone: the approve button needs two scrolls; no sticky decision bar.
3. Manager card: the cap bar is separated from the two limit lines; the colour legend for the two marks is missing (a black mark and a red mark with no key).
4. Manager card heading "Why you?" is a question to the manager written from the technician's point of view; the reasons come before what is being approved. Safety line "mgrSafety" and the hash fold sit under the decision with the same weight as the decision.
5. Ops Live: columns of 250 px and 1100 px; "Safety checks" jammed under the job list.
6. Ops Live: the trace table puts the correlation id (an internal) and the work order in equal columns beside the sentence, in a 609 px box.
7. Ops Team: five-field invite form always expanded above the table; the people table sits below the fold.
8. Ops header: role pill reads "Ops Desk · ops"; the name and the role are the same word twice.
9. The `h2` section titles duplicate the tab names; "Job and draft" repeats the draft phase.

## Evidence index (file and rule)

- `src/styles.css:29` `font-size: 18px`; `:140` `button, select { min-height: 3.5rem }`; `:147` `select, input { min-height: 3.5rem }`; `:156` `button.primary { min-height: 4.5rem }`.
- `src/styles.css` `.two-column { grid-template-columns: 1fr 1fr }` without `minmax(0, 1fr)`.
- `src/styles.css` `table { width: 100% }` with no wrapper and no responsive rule.
- `src/styles.css` `.top { gap: 0.75rem 1.5rem; flex-wrap: wrap }` and `nav a { min-height: 3.5rem }`.
- `src/styles.css` `main.manager` two column at `min-width: 60rem`.
- `src/components/OpsTeamPanel.tsx` six column table with two row buttons; `src/screens/Ops.tsx` four column trace table.

## Before and after

Second walk of every screen after the rebuild, same private stack, same four widths. Numbers are measured the same way.

| Measure | Before | After |
|---|---|---|
| Base text size, comfortable / compact | 18 px everywhere | 17 px technician, 15 px elsewhere |
| Control height outside the technician screens | 63 px | 36 px (row actions 28 px) |
| Technician control height / main action | 63 px / 81 px | 48 px / 72 px |
| Technician job card | 339x138 and 339x112 | 343x90, status as a chip |
| Technician header | 104 px, truncated title, 63 px icon buttons | one compact bar, full title, 48 px icon buttons |
| App header (manager, ops) at 375 | 122 px, two rows | 52 px, one row, user menu |
| Manager at 375: page height / Approve visible without scrolling | 1517 px / no, two scrolls | 1076 px / yes, sticky bar (Approve 309x52, Reject 309x44, 24 px apart) |
| Manager at 1280: columns | two equal 613 px columns, left one empty, decision below the fold | 320 px queue and a 736 px card, decision on the first screen |
| Ops Live at 375: layout width | 406 px (31 px sideways), trace id clipped | 375 px, events as labelled cards |
| Ops Live with a job open at 375 | 433 px wide, two tables 377 px in a 339 px card | 375 px, stock and draft as stacked cards |
| Ops Team at 375 | 696 px wide, 659 px table in a 339 px card | 375 px, one card per person with a Disable button |
| Ops at 1280 | columns 250 px and 1100 px tall, 63 px buttons, five fat fields | timeline and jobs side by side, job detail in two columns, safety checks and demo reset in their own cards, 36 px controls |
| Team at 1280 | fields spread over 1100 px, table rows 80 px | people table with status chips and row actions, invite form in a 21 rem side card |
| Tables below 640 px that scroll sideways | 4 | 0 (`DataTable`) |
| Tests | 243 | 264 |

By screen:

- Sign in: a centred 28 rem card with a header brand mark; demo people in a 2 by 2 grid. 375 to 1440 look the same.
- Technician first run, home, job, read-back, saved, menu: same one-screen job view and pinned bar, calmer. Chips are small, the total is the biggest text, the CONFIRM and AGLA KAAM buttons stay 72 px. The menu has real switches and language buttons in one row. On 768 and above the phone column sits on a grey surface with a border and shadow, so it reads as a deliberate panel.
- Manager card: who and how long it has waited on top; reasons as amber rows; lines with amounts on the right; the cap bar has a legend that names both marks; note field; sticky decision bar. A superseded card shows a warning block and a single "see new" button.
- Ops Live: a filter bar (work order and search) over a table of plain sentences; the trace id shows only on wide screens.
- Ops Team: table with status chips; assign rows; invite card; toasts for outcomes.

Not done, and why:

- Dark theme: not built. The tokens make it a small change if it is wanted.
- A visual timeline rail for the Live trace: the table is kept because Ops tests and screen readers rely on its row structure.
- Mic level meter: built by the mic and voice work (`components/MicLevel.tsx`). The empty reserved row this review left for it was removed when the two branches were integrated.
- Structured reject reasons (UX plan M-3) and any other item that needs a frozen interface: untouched.

## Visual polish pass (4 Dec 2026, branch `claude/ui-polish-31df94`)

Method: own database `ui_polish`, Core on 8341 with demo login, Vite on 5341, built-in browser at 375x812 and 1280x800 (768 and 1440 checked for the sign in layout rules only). Mic capture is blocked in the pane, so live voice states were staged by setting the state on the real components and checked against the unit tests. Screenshots are kept outside the repo.

Findings and fixes (CSS, markup and icons only; no hooks, data loading or voice logic touched):

| Area | Before | After |
|---|---|---|
| Sign in | A white card on grey under a header with the word FieldSure. No value line, no brand. | Deep blue brand panel with mark, wordmark and one line ("Say the repair. We check it, you confirm it."), three plain points from 640 px, card on top of it on a phone, side by side from 896 px. The shell header is not shown when signed out. |
| Brand mark | An "F" in a blue square made with `::before`. | `BrandMark` (inline SVG: voice bars ending in a tick), used in the shell, sign in and the boot screen. |
| Tech voice state | Three mic symbols: a header dot with a state word, a small icon with an empty label in a level strip, and a 5 rem ring in the body. | One indicator: a 40 px badge whose colour and pulse show the state (grey off, green listening, filled green hearing, blue speaking, amber waiting, red blocked), the state in 17 px words, and the level meter, in one strip. The header keeps only the job name. Paused and ended still show through `statusText`. |
| Undefined tokens | `.mic-level` used `--ink` and `--radius-md`, which do not exist. | Replaced by real tokens. |
| Conversation | Plain lines "You: ..." in 13 px, history in a fold under them. | Chat bubbles: you on the right in the accent tint, FieldSure on the left in grey, a small name label, text wraps at 85% width. The history fold uses the same bubbles. The list name and structure are unchanged. |
| Tech first run | Heading in a corner, empty screen. | Mic steps centred with a large badge (red when refused); language step has a muted subtitle. |
| Tech home | A second header strip saying "Hello Ravi" above "Today's jobs". | The greeting is the page title, "Today's jobs" a quiet label. |
| Profile menu | Items centred or left by chance, language line and badge misaligned, short targets. | One left edge, 44 px items, muted language line. |
| Ops Team at 375 | The role filter tabs made the page 462 px wide. | Tabs wrap; the page is 375 px. |
| Script rendering | `line-height: 1.2` on buttons clipped Devanagari and Telugu marks. | `:lang(hi)` and `:lang(te)` get 1.5 to 1.6. |

Decisions for the owner:

1. Font. The app uses the system stack. A self-hosted face (for example Inter plus Noto Sans Devanagari and Telugu, about 300 KB as variable woff2) would make the product look the same on every phone, but it adds binary files and a licence note. Not done; say yes and it is a small change in `tokens.css` and `index.css`.
2. Scroll to the newest bubble. The technician screen shows older turns above newer ones and does not scroll to the latest. That needs a ref and effect in `Tech.tsx` next to the voice and draft logic, so it was left to the session that owns it.
3. The mic badge animates only while the state is listening, hearing or speaking, and reduced motion turns it off (global rule).
