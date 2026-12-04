# UI benchmark, round 2: first page, motion, colour and type

Date: 5 Dec 2026. This answers the owner's feedback on round 1: the first page and modal cards should have words that stream or scroll and cards that arrive and fade in slowly, the colour theme does not look good, and the font does not look good. It extends `benchmark-research.md`, `benchmark-gaps.md` and `design-language.md`. Where round 2 and the round 1 spec disagree, round 2 wins (the round 1 spec has a pointer at the top).

Files added in this round:

| File | What it is |
|---|---|
| `mockups/first-page.html` | Working prototype of the new first page: staged headline, a live example card whose words stream and whose steps scroll in, a modal approval card that arrives slowly. Has a motion on/off switch and honours reduced motion. |
| `mockups/themes.html` | Three palettes and four fonts side by side on the same content, including Devanagari and Telugu lines. |
| `benchmark/firstpage-*.png` | Frames of the prototype at set times (for the motion), `themes-and-fonts.png`, and refreshed `mockup-*.png`. |

Both HTML files load fonts from Google Fonts for preview only. The app would self-host them.

## 1. What I got wrong in round 1

1. **I judged colour by contrast only.** Every pair passed, and that is still true, but passing contrast is not the same as looking designed. The round 1 look was cool grey, a corporate blue (`#174ea6`) and a navy header. Nothing in it is specific to FieldSure, and it reads as a default enterprise template.
2. **I accepted the system font.** On a Mac the system font is San Francisco, which looks almost the same as Inter (see `benchmark/themes-and-fonts.png`, the first two cards). So swapping to Inter alone will not change how it looks on a Mac. The difference shows on the technician's Android phone (Roboto or a vendor font) and on Windows (Segoe), where the look is not under our control. The bigger levers are size, weight and letter spacing. Our stylesheets use `letter-spacing` three times (all in `ops.css`) and every heading is semibold, which is the opposite of what the sites below do.
3. **My motion tokens were all fast (80 to 360 ms).** That is right for a decision control. It is wrong for arrival: the first page and the cards that appear when something new shows up. Every site measured below has a slower, softer tier for that.
4. **I never designed the first page.** The login is a static card on a flat panel. A judge sees it for the first ten seconds of the demo.
5. **I made the header dark navy.** Linear moved the other way in March 2026 (a dimmer sidebar so the content wins, lower contrast borders; read on its blog). Round 2 uses a light header and puts the colour in the state band and the primary action.

## 2. What the sites actually do (measured)

Method: on 5 Dec 2026 I loaded each home page in a headless browser at 1280x800, waited 3.5 s, read the computed style of the page body, the first `h1` and the first solid button, and read every stylesheet the page loaded for `@keyframes` names, `cubic-bezier` curves and `prefers-reduced-motion`. I looked at screenshots of Vapi, Deepgram, Cartesia, Linear, ElevenLabs and Granola. No screenshot is committed, because they belong to those companies. Only the measured facts are below. Limits: these are marketing home pages, not their logged-in products (those were not visible); only the first 15 keyframe names per site were listed; one site (Jobber) served a bot check and is excluded, so 14 sites are counted.

### Type

| Site | Page text | Hero heading | Size, weight | Tracking (em) |
|---|---|---|---|---|
| Linear (linear.app) | Inter Variable | Inter Variable | 64 px, 510 | -0.022 |
| ElevenLabs (elevenlabs.io/agents) | Inter | Waldenburg (custom) | 44 px, 300 | -0.02 |
| Brex (brex.com) | Inter | Inter | 72 px, 600 | -0.02 |
| Vercel (vercel.com) | Geist | Geist | 64 px, 400 | -0.06 |
| LiveKit (livekit.io) | Public Sans | custom display | 48 px, 300 | -0.025 |
| Deepgram (deepgram.com) | Work Sans | custom display | 100 px, 600 | -0.02 |
| Vapi (vapi.ai) | custom sans | custom display | 80 px, 600 | -0.05 |
| Stripe (stripe.com) | sohne-var | sohne-var | 48 px, 300 | -0.02 |
| Granola (granola.ai) | custom sans | custom serif | 77 px, 400 | -0.02 |
| Cartesia (cartesia.ai) | custom sans | custom serif | 40 px, 500 | -0.01 |
| ServiceTitan (servicetitan.com) | Nunito Sans | Sofia Pro | 44 px, 600 | -0.05 |
| Ramp (ramp.com) | Lausanne | Lausanne | 64 px, 400 | about 0 |
| Retell (retellai.com) | Untitled Sans | condensed display | 80 px, 100 | -0.02 |
| Perplexity (perplexity.ai) | custom sans | same | 26 px, 400 | -0.005 |

What this says:
- Large headings use **tight tracking, about -0.02 em** (nine of the fourteen are between -0.01 and -0.025), and a **light or medium weight (100 to 510)** in ten of fourteen. The other four use 600. Bold 700 is not used by any of them for the hero.
- Five of the fourteen use a free family for page text: Inter (Linear, ElevenLabs, Brex), Geist (Vercel) and Public Sans (LiveKit). The rest pay for a custom family, which we will not do.
- Two (Granola, Cartesia) use a serif for the large headline. That is a warmth signal. It is a taste decision for the owner and not a recommendation here, because a serif on a safety screen with numbers is a risk and the Indic fallback has no matching serif.

### Colour

| Site | Page background | Text | Accent seen on a solid button |
|---|---|---|---|
| Vapi | near black `#0e0e13` | cream `#fffaea` | black and white buttons on a dark green photo |
| Linear | near black `#08090a` | `#f7f8f8` | indigo `#5e6ad2` |
| LiveKit | near black (oklch 0.13) | light grey | cyan text on dark |
| ElevenLabs | warm white `#fdfcfc` | black | black pill buttons |
| Deepgram | warm off white `#fcfaf8` | `#1d1d1d` | magenta (seen, not measured) |
| Perplexity | off white `#fbfbfb` | black | grey tint |
| Cartesia | `#fefefe` | `#1e1c1a` | green (seen, not measured) |
| Stripe | transparent over white | black | violet `#533afd` |
| Brex | transparent over white | `#15191e` | orange `#ff3d00` |
| ServiceTitan | white | `#17191c` | blue `#0265dc` |

What this says: three groups. Near black with cream or white text and one soft accent (Vapi, Linear, LiveKit). Warm off white with near black ink (ElevenLabs, Deepgram, Perplexity, Cartesia). White with one strong brand colour (Stripe, Brex, ServiceTitan). **Pure cool grey with a corporate navy is not in the list.** Every one of them uses one accent colour and keeps it for actions and highlights.

### Motion

| Site | Names of animations on the home page (from their CSS) | Curves | Durations seen |
|---|---|---|---|
| Deepgram | `vhOrbArrive`, `vhWordRise`, `vcCardIn`, `vcDotsIn`, `vhCtaIn` (a staged hero: orb, then words, then card, then button) | `(.16,1,.3,1)`, `(.22,1,.36,1)` | .22 s to 1.04 s |
| Vapi | `fhero-bubble-in`, `fhero-phone-pulse`, `card-spotlight` | `(.32,.72,0,1)` | .15 s to 2.4 s |
| Cartesia | `transcription-slide-in`, `transcription-slide-out`, `scroll-fade-reveal-t` and `-b`, `tw-shimmer` | `(.4,0,.2,1)` family | .15 s to 2 s |
| ElevenLabs | many letter and card animations | `(.16,1,.3,1)`, `(.5,0,.15,1)` | .6 s to .8 s, loops of 1.8 to 3.5 s |
| Vercel | `modal-appear`, `soft-fade-in`, `slide-in`, `fade-in`, `fade-out` | `(.5,.25,.35,1)` | .1 s to .7 s |
| Granola | `overlayShow`, `contentShow`, `dialogContentShow`, `slideUpAndFade` | `(0,0,.2,1)` | .075 s to .15 s UI, loops of 2.4 to 4 s |
| Linear | `scaleIn`, `scaleOut`, `slideFromRight`, mobile menu in and out | `(.32,.72,0,1)` | .1 s to .4 s |
| Perplexity | `fadeIn`, `highlightFade`, `blink`, `gridDotFade` | `(.16,1,.3,1)` | .15 s to 1 s |
| LiveKit | `enter`, `exit`, `shimmer`, `pulse` | `(.19,.02,.09,1)` | .1 s to .5 s |
| Ramp | `skeleton`, `accordion-down`, `slideDownAndFade` | `(.16,1,.3,1)` | .15 s to .5 s |

`prefers-reduced-motion` appears in the CSS of 12 of the 14 sites (not on Retell or Brex).

What this says:
- **Two curves carry the field.** An "expo out" curve `(.16,1,.3,1)` (ElevenLabs, Perplexity, Deepgram, Ramp, Stripe's close cousin `(.22,1,.36,1)`) for things that arrive, and an iOS style sheet curve `(.32,.72,0,1)` (Vapi, Linear) for things that slide. Both start fast and settle slowly, which is why a card looks like it "comes in slowly" while it is already usable.
- **Two speed tiers.** Controls and dialogs: 0.1 to 0.4 s. Hero and reveal: 0.6 to 1.0 s with a stagger.
- **Hero is staged**, not one fade. Deepgram's names say it plainly: orb, words, card, call to action in order.
- **Transcripts slide and scroll**, and the edges fade (Cartesia's `transcription-slide-in/out` and `scroll-fade-reveal`).
- **Modals are two animations**: the scrim fades, the card moves and fades a little later (Granola and Vercel use separate overlay and content animations).

## 3. The rules this gives FieldSure

### 3.1 Two speed tiers, and one rule that stops "slow" from hurting

| Tier | Duration | Curve | Use |
|---|---|---|---|
| Control | 80 to 240 ms | ease-out | Press, focus, chip, state icon, toast |
| Arrival | 420 to 720 ms | expo out `(.16,1,.3,1)` | Modal card, sheet, new request card, first page |
| Hero | 700 to 1000 ms, stagger 70 to 90 ms per item | expo out | First page headline and cards only, once per session |
| Exit | 160 to 200 ms | ease-in | Anything that leaves |

**The rule:** arrival is slow to look at, never slow to use. A card is interactive at the first frame. Approve and Confirm are never disabled by an animation. The only deliberate delay is the one in round 1 (1 s after a superseded swap, so a tap meant for the old version cannot land on the new one). Total animated stagger in a modal is at most 450 ms.

### 3.2 Words that stream, scroll and fade: what may and what may not

| Content | Behaviour | Why |
|---|---|---|
| Agent's spoken line shown as text, partial heard text | Words appear one by one, each word fades up 3 px in 260 ms, paced at about 6 to 7 words a second (150 ms a word), the same idea as the AI SDK's `smoothStream` (it paces a bursty stream word by word; read via search) | Feels alive and matches speech pace |
| Action timeline rows | One row at a time, 240 ms slide up of 10 px and fade, 900 ms apart in the prototype; older rows dim to 55%, never removed | Shows the work in order |
| Log or transcript container | Fixed height, newest at the bottom, scrolls smoothly, top and bottom edges fade with a CSS mask | Cartesia's pattern. Edges say "there is more" |
| "Why you?" reasons in a modal | Staggered 70 ms, all visible within 450 ms | Reasons matter, so they must not trickle |
| **Quantities, part names, money, the read-back phrase, Approve and Reject** | **Appear whole, at once, with the card. Never streamed word by word** | A person decides on these. A half drawn "2 kg" is a wrong read waiting to happen |
| Errors, stale banners, countdown | Appear whole, no delay | They are about safety |

Streaming speed limit: the whole streamed text must finish within 4 s even if the text is long. If it would take longer, pace speeds up. A tap anywhere on the card completes it at once.

Language: Hinglish and Telugu-English in this app are romanised Latin text, so splitting on spaces is enough. If native script is ever shown, split with `Intl.Segmenter` for words (the AI SDK notes that its plain word splitting fails for scripts without spaces).

Accessibility: the streaming text is visual only. A screen reader gets the finished sentence once, in a `role="log"` region with `aria-live="polite"`. Per-word announcements are not allowed. Reduced motion (system or the on-page switch) shows all text at once with an 80 ms fade.

### 3.3 The modal card

| Step | Time | What happens |
|---|---|---|
| Scrim | 0 to 420 ms | Fades in, 62% ink, 2 px blur |
| Card | 80 to 700 ms | Moves up 22 px, scales .97 to 1, fades in, expo out |
| Contents | 260 ms plus 70 ms per block | Each block rises 8 px and fades in; six blocks finish near 1 s from open, all are already tappable |
| Focus | at open | Moves to the close control or the heading, never to Approve |
| Close | 200 ms | Card fades and drops 8 px, then the scrim; focus returns to the opener |
| Superseded | 160 ms | Content cross-fades, banner stays until tapped (round 1 rule) |

For the manager's real request, shorten it: scrim 240 ms, card 480 ms, contents stagger 50 ms. The first page preview in the prototype is the slow version because it is a showpiece.

### 3.4 The first page

The prototype is `mockups/first-page.html`. Timeline from page load:

| Time | What appears | Motion |
|---|---|---|
| 0.2 s | A soft indigo orb in the corner | Fade and scale .85 to 1 in 1.4 s, then a 7 s breathing loop (pure CSS, no video) |
| 0.3 s | One line "Voice agent for HVAC repair requests" | Fade |
| 0.5 s to 1.2 s | Headline, one word at a time: "Say the repair. We check it. You confirm it." The middle sentence is dimmer | Each word rises .45 em, 900 ms, 80 ms apart |
| 1.1 s | The live example card | Rises 24 px, fades in, 900 ms |
| 1.5 s | Sub line | Fade |
| 1.8 s | Sign-in card | Rises 18 px, 720 ms |
| 1.9 s to 9 s | The example plays the product loop: Listening, the heard words stream in, state changes to Checking, five steps arrive one by one, state ends on "Manager is looking" | Words 150 ms each, rows 900 ms apart, state icon cross-fades |
| After | "Replay" link; the page is still | No endless loops except the orb and the listening ring |

Rules for the first page:
- Dark Ink Night palette on this page only; every screen after sign-in uses the light theme. (Linear and Vapi both open dark. This gives the demo a strong first ten seconds without making the field screens dark.)
- The example card is labelled as an example in the real build ("Example, not live") because it shows made-up data. The prototype omits the label and should not ship without it.
- Sign-in stays first in reading order and in focus order, though it animates in last. A keyboard user or screen reader can reach "Sign in" at any time, and the card is interactive from its first frame.
- Total weight: no video, no image, no script library. One CSS file and a small script.
- Once per session: after the first visit the page shows everything at once (store a flag).

### 3.5 Role screens after sign-in

- Technician: job cards enter with a 60 ms stagger, 240 ms each. The live state band and timeline use the control tier.
- Manager: the queue row for a new request slides in at the top (arrival tier, 480 ms) and the count in the header ticks once. The sheet follows 3.3.
- Ops: new events enter at the top of the feed with the control tier. A pause switch stops all motion on the board.

## 4. Colour: the recommendation

Three palettes are rendered side by side in `mockups/themes.html`. All pass; the choice is taste and fit.

| | A. Paper and Indigo | B. Steel and Cyan | C. Ink Night |
|---|---|---|---|
| Idea | Warm paper, ink text, one indigo accent | Cool, near the current look, teal accent | Near black, cream text, soft indigo |
| Where | Technician and manager (default) | Alternative if the owner wants the cool, HVAC feel | First page, Ops wall display, optional dark mode |
| Closest sites | ElevenLabs, Deepgram, Perplexity, Linear's accent | none exactly | Vapi, Linear, LiveKit |
| Sunlight | Good (light) | Good (light) | Poor in direct sun, so never the technician default |

**Decision (owner, 5 Dec 2026): A, Paper and Indigo, for the app.** C stays for the first page and the Ops board. Original recommendation and reasons: Reasons: warm paper is the most common light choice among the voice and agent products (four of ten with a measured page colour); one indigo accent separates "voice and brand" from the three status colours (green go, red stop, amber wait) so the accent never means "safe" or "danger"; and the technician's outdoor screen stays light.

Tokens for A (light) and C (dark). Contrast computed from the hex values (WCAG relative luminance). All text pairs are 4.5:1 or better and control borders 3:1 or better.

| Role | A, Paper and Indigo | C, Ink Night |
|---|---|---|
| Page | `#f7f5f0` | `#0e0e13` |
| Card | `#ffffff` | `#17171e` |
| Text | `#15151a` (16.70:1 on page) | `#fffaea` (18.44:1) |
| Muted text | `#55535c` (6.94:1 on page, 7.56:1 on card) | `#b4b0a4` (8.88:1) |
| Control border | `#8a8794` (3.23:1 on page, 3.52:1 on card) | `#6f6c78` (3.75:1) |
| Hairline (decorative) | `#dcd9d0` | `#2f2f3a` |
| Accent | `#3b36c9` (7.54:1 on page; white on it 8.21:1) | `#9aa0ff` (8.11:1; page colour on it 8.11:1) |
| Accent tint | `#ecebfb` (accent on it 6.98:1) | `#1d1f3d` (6.72:1) |
| Go | `#0f6b34` (white on it 6.62:1; on its tint `#e3f3e8` 5.75:1) | `#6fd08c` (7.52:1 on `#14301f`) |
| Stop | `#b42318` (white on it 6.57:1; on `#fdeceb` 5.75:1) | `#ff9b94` (7.68:1 on `#3a1b19`) |
| Wait, warn | `#5c3b00` on `#fff1cc` (8.99:1) | `#f3c969` on `#3a2e12` (8.46:1) |
| Speaking | `#0b6b6b` on `#dff1ef` (5.40:1) | `#7fd6d0` on `#10312f` (8.27:1) |

Notes:
- The round 1 value `--brand-deep` and the blue `--accent` are replaced. The bright-sun theme stays and must be rechecked against the new tokens (it overrides them with pure black on white).
- The header is `--bg` with a hairline, ink text and a small ink logo mark. Colour sits in the state band and the primary action.
- State colours are unchanged from round 1 in meaning: listening and hearing use the accent, checking and waiting are amber, speaking is teal, ready to confirm is green, failed is red.
- `--line` for control borders is the only grey that must keep 3:1. Hairlines between rows are decoration.

## 5. Type: the recommendation

1. **Font: Inter (variable), self-hosted.** It is the body font of Linear, ElevenLabs and Brex among the sites above, it has tabular figures (needed for money and quantities), and it is open licence. Alternatives from the same sites: Geist (Vercel) and Public Sans (LiveKit), both shown in `mockups/themes.html`. Choosing Inter mostly buys consistency on Android and Windows, not a new look on a Mac, as noted in section 1.
2. **Self-host, do not call a font CDN.** AGENTS.md says config comes from the environment and images build and run offline; an external font call breaks both and leaks the user's address. Use the `@fontsource-variable/inter` package (or the font file itself) and the Latin subset, with `font-display: swap` and a fallback with matched metrics so the page does not jump. I did not measure the file size; the task below includes measuring it.
3. **No Indic font is bundled.** Hinglish and Telugu-English are romanised Latin. The only native script text is the language names and the "haan confirm" helper line. Keep the existing fallback to Noto Sans Devanagari and Noto Sans Telugu from the device. If a native speaker later asks for script text, add a subset then.
4. **Weights and tracking (this is the real change).**

| Role | Size | Weight | Tracking | Line height |
|---|---|---|---|---|
| Display (first page headline) | clamp 40 to 76 px | 500 | -0.035 em | 1.02 |
| Headline (state word, totals) | 24 px | 500 | -0.02 em | 1.2 |
| Title (card, sheet) | 20 to 22 px | 600 | -0.015 em | 1.25 |
| Body | 15 px (17 px technician) | 400 | -0.003 em | 1.5 |
| Label, chip, button | 13 to 15 px | 600 | 0 | 1.3 |
| Caption, time | 12 px | 500 | 0 | 1.4 |
| IDs and hashes | 13 px | 500, monospace stack | 0 | 1.4 |

   Bold 700 is not used. Weight 600 is for small things (buttons, labels, chips). Large text is 500, because large bold text looks heavy and clumsy, which is part of what makes round 1 read as plain.
5. **Numbers.** Tabular figures on. One thing to know: in `benchmark/themes-and-fonts.png` the lowercase l and the capital I look the same in all four fonts at 17 px, and Inter's disambiguation alternates were not tested. So ids, part codes and hashes (WO-4412, R410A, 8f40cbf7) go in the monospace stack, where 0, O, l and I differ, and the read-back never relies on a letter that could be read two ways.

## 6. Added tasks

These add to the list in `design-language.md` section 10 (numbers continue from 16). "Depends" has the same meaning as before: wait for the parallel technician and dashboards research without my having read it.

| # | Task | Files likely touched | Effort | Risk | Depends |
|---|---|---|---|---|---|
| 17 | **Theme swap to Paper and Indigo.** New tokens, update the bright-sun override, extend the contrast test with every pair in section 4. | `styles/tokens.css`, `core/contrast.test.ts`, `docs/ux/design-system.md` | M | medium (touches every screen, contrast tests must pass) | none |
| 18 | **Self-hosted Inter and the new type scale.** Add the font package, `@font-face` with swap and a metric-matched fallback, scale and weights from section 5, remove bold 700, measure the added kilobytes and write them in the runbook. | `apps/web/package.json`, `apps/web/index.html`, `styles/tokens.css`, `styles/base.css`, `docs/runbook.md` | S to M | low (licence is open; check bundle size) | none |
| 19 | **Arrival tier and modal motion.** Add the tier tokens, apply the modal sequence to `Sheet` and the approval card. Quantities and buttons never animate. | `styles/tokens.css`, `components/ui/Sheet.tsx`, `styles/components.css` | S | low | dashboards research (manager sheet), merge after the approval-sync fix |
| 20 | **New first page.** The staged headline, example card, sign-in card, Ink Night palette, once-per-session flag, reduced-motion path, labelled as example. Keyboard order stays sign-in first. | `components/LoginView.tsx`, `components/LoginView.test.tsx`, `styles/components.css` (new `login.css`) | M | medium (it is the entry to every role; the Google sign-in flow and demo login must be untouched) | none |
| 21 | **`StreamingText` component.** Paces final text word by word, completes on tap, a screen reader gets the finished sentence once, no streaming for decision content. The real partial transcript needs a new voice message type: raise a change request, do not guess. | `components/ui/StreamingText.tsx` (new), `components/tech/*`, `docs/change-requests.md` | M | medium | technician research |
| 22 | **Scrolling log with edge fade** inside `ActionTimeline` and the Ops feed, with a pause switch. | `components/ui/ActionTimeline.tsx`, `styles/components.css` | S | low | follows task 4 |
| 23 | **Dark Ink Night theme** for the first page and the Ops board, switchable. | `styles/tokens.css`, `styles/ops.css`, `components/LoginView.tsx` | M | low | dashboards research (Ops) |

Task 17 is now unblocked by the palette decision. Order I would take: 18 and 17 together (a small visible win, no dependency), then 20 (the first ten seconds of the demo), then 3 and 4 from round 1 (live state and timeline), then 19 and 21.

## 7. Honest limits

- Measured pages are marketing home pages. How these products animate inside the logged-in app was not seen.
- Font and colour choices are taste calls with evidence behind them. The owner should look at `mockups/themes.html` and `mockups/first-page.html` in a browser and pick; I cannot see on a real technician's phone or in direct sun.
- The first page prototype was checked for rendering in a headless browser, with frames at 0.45, 1.4, 2.6, 5 and 9.5 s. It was not tested with a screen reader, on a slow phone, or on a real Android device.
- The streaming pace (150 ms a word) and the 4 s cap are my starting values and need a look with real transcripts.
- Round 1's rule list, task list and mockups still stand except where this document replaces them.
