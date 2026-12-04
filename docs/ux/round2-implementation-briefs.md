# Round 2 implementation briefs

Ready to hand to a web agent. Source of truth for values: `benchmark-round2.md` (palette, type, motion) and `design-language.md`. Owner decision, 5 Dec 2026: Paper and Indigo for the app, Ink Night for the first page and Ops.

Rules for every brief: stay in `apps/web` and `docs/`, no frozen files, run `make web-lint`, `make web-test`, `make web-build`, check 375x812 and 1280x800 for sideways scroll, and keep the bright-sun theme working. Small commits, one concern each. Do not run this at the same time as the approval-sync session if both touch `Manager.tsx` or `components.css`; merge that one first.

## Brief A (task 17): Paper and Indigo theme

Goal: replace the colour tokens, with no change to layout.

Do:
1. In `src/styles/tokens.css` set the light values from `benchmark-round2.md` section 4, column A: `--bg #f7f5f0`, `--card #ffffff`, `--text #15151a`, `--muted #55535c`, `--line #8a8794`, `--line-soft #dcd9d0`, `--accent #3b36c9`, `--accent-tint #ecebfb`, `--go #0f6b34`, `--ok-bg #e3f3e8`, `--stop #b42318`, `--stop-bg #fdeceb`, `--warn-text #5c3b00`, `--warn-bg #fff1cc`. Add `--speak #0b6b6b` and `--speak-bg #dff1ef`. Set `--surface-2 #efede6`, `--surface-3 #e5e2d9`. Set `--info-text #2d2aa0` on `--info-bg #ecebfb`, `--stop-text #8a1a12`. Derive hover values (about 8% darker) and check them.
2. Keep every colour as a plain hex value, because `src/core/contrast.test.ts` reads them.
3. Recheck the `:root.bright-sun` block. It overrides many tokens with black and white. Make sure it also overrides the new `--speak` pair so it stays at 7:1.
4. Extend the contrast test: add pairs `speak` on `speak-bg`, `accent` on `bg`, `accent` on `accent-tint`, and `line` on `bg` and on `card` at 3:1. Do not weaken any existing line.
5. Header: where the app shell header uses `--brand-deep` or a dark fill, change it to `--bg` with a 1 px `--line-soft` bottom border and ink text (find users with `grep -rn "brand-deep\|brand-soft" src`). Leave the login panel as it is; Brief C replaces it.
6. Update the palette paragraph in `docs/ux/design-system.md`.

Done when: contrast test passes with the new pairs, no hard coded hex outside `tokens.css`, screens at both widths look right, and bright-sun still reads as black on white.

Risk: medium (touches every screen). Effort: M.

## Brief B (task 18): Inter and the type scale

Goal: one bundled font and the weights and tracking from `benchmark-round2.md` section 5.

Do:
1. Add `@fontsource-variable/inter` to `apps/web/package.json`. Import the Latin subset only, from `src/main.tsx` or `base.css`, with `font-display: swap`. Self-hosted: no call to a font CDN.
2. Set `--font` to Inter first, then the current system stack, then Noto Sans Devanagari and Noto Sans Telugu as now. Add a fallback `@font-face` with `size-adjust` so layout does not jump while Inter loads.
3. Add a monospace token for ids and hashes (`WO-4412`, part codes, `8f40cbf7`).
4. Apply the table in section 5: display 500 at -0.035 em, headline 500 at -0.02 em, title 600 at -0.015 em, body 400 at -0.003 em. Remove weight 700 and any `--fw-bold` use. Turn on tabular figures wherever money, quantities and times show.
5. Write the added font size in kilobytes in `docs/runbook.md` (measure the built asset, do not estimate).

Done when: `make web-build` passes, the built output has Inter files and no external font URL, headings at 375 and 1280 follow the table, and Hindi and Telugu labels still render from the fallback fonts.

Risk: low. Effort: S to M. Can ship in the same pull request as Brief A or separately.

## Brief C (task 20): new first page

Goal: replace the sign-in screen's look with the staged first page in `mockups/first-page.html`, without touching the sign-in logic.

Do:
1. Keep `LoginView` behaviour: Google sign-in, the demo people list, error handling, language. Only change markup and styles. All existing `LoginView.test.tsx` tests must pass unchanged, plus new tests below.
2. Layout from the prototype: dark Ink Night page (`#0e0e13`, cream text), small eyebrow line, headline split into word spans, the example card, the sign-in card. Single column at 375, two columns from 860 px.
3. Motion from `benchmark-round2.md` section 3.4: orb, words rising 80 ms apart, example card at 1.1 s, sign-in card at 1.8 s. Use CSS animations with delays. The example card plays its steps with one small effect and a timer, and clears its timers on unmount.
4. The sign-in card must be first in focus order and interactive from its first frame. Animation is `opacity` and `transform` only.
5. Label the example card "Example, not live" and use made-up data only.
6. Once per session: store a flag in `sessionStorage` (wrapped in try and catch) and show everything at once on later loads. Reduced motion (the system setting, and the `fieldsure.prefs` motion switch if task 1 from `design-language.md` has added it) shows everything at once with an 80 ms fade.
7. Tests: the headline text is in the document once for a screen reader (use `aria-label` on the heading and `aria-hidden` on the word spans), the sign-in button is reachable by keyboard before the example card, and with reduced motion the timers do not run.

Done when: the prototype and the real page look the same at 375 and 1280, all login tests pass, the page weighs no more than the current one plus Brief B's font, and nothing external loads.

Risk: medium (entry to every role). Effort: M.

## Brief D (task 19): arrival tier and modal motion

Goal: cards and sheets arrive softly and stay usable from the first frame.

Do:
1. Add tokens: `--dur-control 160ms`, `--dur-arrival 560ms`, `--dur-exit 200ms`, `--ease-arrival cubic-bezier(.16,1,.3,1)`, `--ease-exit cubic-bezier(.4,0,1,1)`.
2. In `components/ui/Sheet.tsx` and `styles/components.css`: scrim fades in 240 ms; card moves up 16 px and fades in over `--dur-arrival`; contents blocks stagger 50 ms, at most 450 ms in total; exit uses `--dur-exit`.
3. Do not animate quantities, part names, money, the read-back phrase, or Approve and Reject: they are present at the first frame.
4. Focus goes to the heading or close control on open, never to Approve. Escape closes. Focus returns to the opener.
5. Reduced motion: instant, 80 ms opacity only.
6. Test: with fake timers, the Approve button is enabled and in the document at time zero.

Risk: low. Effort: S. Merge after the approval-sync fix.

## Not briefed yet

Task 21 (`StreamingText`) needs a decision on whether a partial transcript message is added to the voice protocol (frozen `docs/api.md` and `voice/protocol.ts` rules apply, so it starts as a change request). Task 23 (dark theme for Ops) waits for the dashboards research.
