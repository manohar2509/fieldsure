# Web design system

Plain CSS with tokens, no UI framework and no icon library. Source: `apps/web/src/styles/`.

| File | What it holds |
|---|---|
| `tokens.css` | Every colour, size, space, radius, shadow and the two density modes. Colours are hex values on purpose: `src/core/contrast.test.ts` reads them. |
| `base.css` | Reset, type, buttons, form controls, switch, details. |
| `components.css` | App shell, user menu, cards, chips, banners, tables, stacked rows, empty state, skeleton, dialog and sheet, toasts. |
| `tech.css`, `manager.css`, `ops.css` | The screens. Only layout; colours and sizes still come from tokens. |

## Palette

Paper and Indigo (owner decision, 5 Dec 2026). Warm neutrals (`--bg` `#f7f5f0`, `--card`, `--surface-2`, `--surface-3`, `--line-soft`), ink text, one indigo accent (`--accent` `#3b36c9`, it means voice and brand, never safe or danger), a teal pair for the agent speaking (`--speak`, `--speak-bg`), and semantic colours: green `--go` (approve, start, confirm), red `--stop` (reject, cancel, reset), amber for warnings, indigo tint for information. Text is 7:1 or better on the page; every text pair is 4.5:1 or better, and every pair is 7:1 or better in the bright-sun theme (`:root.bright-sun`: black on white, 2 px borders). Control borders and the focus ring are 3:1 against the page and the card. Ink Night (`.ink-night`: page `#0e0e13`, cream text, soft indigo accent) is a scope class for the first page and, later, the Ops board; every other screen stays light. `src/core/contrast.test.ts` checks all of these pairs.

## Type

System font stack with Segoe UI Variable, Roboto and Helvetica fallbacks, then Noto Sans Devanagari and Telugu and the Windows and Apple script fonts (Nirmala UI, Kohinoor). Scale: 12, 13, 15, 17, 20, 24, 32 px (`--fs-xs` to `--fs-3xl`). Body size follows density. Money, quantities and times use `.money`, `.num` or `.tnum` for tabular numerals.

## Space and shape

Space is a 4 px base in 8 px steps: `--s-1` 4, `--s-2` 8, `--s-3` 12, `--s-4` 16, `--s-5` 20, `--s-6` 24, `--s-8` 32, `--s-10` 40. Radii 4, 6, 10 px. Cards have a 1 px hairline and a light shadow; sheets and menus use the large shadow.

## Density

| Mode | Where | Control | Main action | Body |
|---|---|---|---|---|
| Comfortable (`.density-comfortable`) | Technician screens | 48 px | 72 px | 17 px |
| Compact (default) | Sign in, manager, ops | 36 px | 44 px | 15 px |

Only the technician's primary action and thumb controls are large. Everything else uses the compact scale, or the comfortable scale's refined small sizes. Neighbouring controls are at least 12 px apart; Reject is 24 px from Approve.

## Components

- Buttons: default is the quiet outlined button. `.brand`, `.go`, `.stop` are filled. `.reject` is red text and border (never a red fill beside a green one). `.quiet` has no border. `.primary` is a size, not a colour. `.sm` is a 28 px row action.
- `DataTable` (`components/ui/DataTable.tsx`): a real table from 640 px, a list of labelled cards below. One layout is rendered at a time and nothing scrolls sideways. Columns can mark a row title, row actions, a column to hide on a phone, and a tooltip for raw names. `useNarrow` is the breakpoint helper.
- `Chip`, `EmptyState`, `Skeleton`, `Icon`, `Sheet` (bottom sheet on a phone, centred dialog from 640 px), `Toasts` (`useToasts`, `ToastRegion`), `UserMenu`.
- App shell: sticky 52 px header with brand mark, one nav tab, user menu. The technician screens have no shell; they have their own header.

## Rules

Do not add sizes or colours outside the tokens. A table is always a `DataTable`. A grid child that holds text or a table needs `min-width: 0` (checked in `src/core/styles.test.ts`). The mic level meter plugs in at `components/tech/MicLevelSlot.tsx`.
