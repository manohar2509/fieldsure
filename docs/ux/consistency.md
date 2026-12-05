# One look across the app: type, colour, shape, placement

Status: applied to the tokens and the shared header on 5 Dec 2026 (branch `codex/opening-page`). The rules below are what every screen follows. Values live in `apps/web/src/styles/tokens.css`; a screen never writes its own hex, font size or radius.

## Measured before and after (computed styles in a browser)

| | Technician | Manager | Ops |
|---|---|---|---|
| Header before | ink, 60 px | paper, 52 px | paper, 52 px |
| Header after | ink, 60 px | ink, 60 px | ink, 60 px |
| Page title (h1) before / after | 24 | 20 / 24 | 20 / 24 |
| Card radius before / after | 14 | 10 / 14 | 10 / 14 |
| Button radius before / after | 12 | 6 / 12 | 6 / 12 |

Also removed: seven raw hex colours and eight one-off radii in `tech.css`.

## Type (Inter, tabular numerals for money, quantities and time)

| Role | Token | Weight | Colour | Used for |
|---|---|---|---|---|
| Page title | `--fs-2xl` 24 | 500, tight | `--text` | one `h1` per screen |
| Section title | `--fs-xl` 20 | 600 | `--text` | `h2` |
| Item title | `--fs-lg` 17 | 600 | `--text` | `h3`: a request, a job, a part |
| Notice title | `--fs-md` 15 | 600 | the notice's own text colour | amber, red, green and blue cards |
| Body | `--fs-md` 15 (17 on the technician, by density) | 400 | `--text` | sentences |
| Secondary | `--fs-sm` 13 | 400 | `--muted` | under a title, helper text |
| Label | `--fs-xs` 12 | 600, spaced 0.04em, upper case | `--muted` | section labels, table headers, "Customer pays" |
| Caption and chip | `--fs-xs` 12 | 500 to 600 | the chip's pair | times, chips |
| Hero amount | `--fs-2xl` 24 | 600 | `--text` | the money a decision is about |

Only weights 400, 500 and 600. Hindi and Telugu keep the taller line height already set for them.

## Colour

| Role | Token | Never used for |
|---|---|---|
| Action, link, selection, progress | `--accent` indigo | status |
| Header, steps | `--ink`, `--ink-2`, `--on-ink`, `--on-ink-muted`, `--ink-line`, `--ink-accent`, `--on-ink-warn` | content |
| Fine | `--ok-bg` / `--ok-text` | an action |
| Needs attention | `--warn-bg` / `--warn-text` / `--warn-line` | an action |
| Blocked, rejected, destructive | `--stop-bg` / `--stop-text`, `--stop` for the Reject button | a neutral state |
| Changed | `--accent-tint` / `--info-text` | an error |

Status always has a mark and words as well as a colour. Contrast is checked by `src/core/contrast.test.ts` (text 4.5:1, bright sun 7:1, header marks 3:1).

## Shape and space

Cards and sheets 14 px (`--radius-lg`), buttons, inputs and notices 12 px (`--radius`), small marks 6 px (`--radius-sm`), chips and avatars round. Space steps are 4 px multiples (`--s-1` to `--s-10`). Primary action 60 px on the technician screens, 48 px on manager and Ops. Tap targets never under 44 px on a touch screen.

## Placement

| Thing | Where |
|---|---|
| Brand | top left of the header; the page title or the tabs follow it; live dot and avatar at the right |
| Page title | top left of the page, with one line of secondary text under it |
| Status chip | right side of the card header |
| Money and quantities | right aligned, tabular, with the unit; the label sits above or beside, never inside the number |
| Status mark | left of the line it is about |
| Primary decision | pinned bar at the bottom of the request (desktop: bottom right; phone: full width); the destructive choice is separate and outlined |
| Notices | above the content they explain, never below the action |
| Empty and error states | centred in the pane they belong to, with the next step |

## How it is kept

- A change to a screen reuses a class or a token; a new colour or size goes into `tokens.css` first.
- `grep -nE "#[0-9a-fA-F]{3,8}" apps/web/src/styles/*.css` outside `tokens.css` should only find `#000` in mask gradients.
- The mockups in `docs/ux/mockups/` follow these values; where a mockup differs, this file wins.
