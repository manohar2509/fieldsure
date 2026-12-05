# UI foundation: what was built and how it differs from the mockups

Branch `claude/ui-foundation-3ff715`. Screenshots (2x) in this folder: `first-page-375.png`, `first-page-1280.png` (after the example has played; `-t1s` is one second in), `tech-*`, `manager-*`, `ops-*` for 375x812 and 1280x800, `header-*` for the shared header per role and `header-menu-*` for the open avatar menu. They were taken against a local build with the demo people. The technician screenshots show the first-run language choice, because a new demo technician has not chosen a language yet. No sideways scroll at either size on any screen.

Components and props: `components.md`.

## Deliberate differences from `mockups/`

1. **Fonts.** The mockups load Inter and JetBrains Mono from Google Fonts. The app self-hosts Inter (Latin subset) and uses the system monospace stack. No font request leaves the app.
2. **Header mark.** The mockup header uses an ink square with a plain bar logo. The app keeps the existing `BrandMark` (bars and a tick), drawn in ink on the light header.
3. **First page.** Same layout, orbs, headline timing, example steps and copy as the prototype, with these changes: the example is labelled "Example, not live"; the sign-in card is first in the document and focus order; the prototype's "Preview a manager approval" button and "Motion" toggle are not built (no stored motion preference yet); the sign-in card holds the real Google button and the Demo people list. The example card plays once, with a Replay link, and shows everything at once on later loads in the same session or with reduced motion (80 ms fade).
4. **Header content.** The technician header shows the brand on the job list and the back arrow with the job title on a job (the wordmark is hidden on a phone then). There is no live state dot in the header yet, because `LiveState` is placed by the technician session. Manager and Ops show one tab each; Ops tabs come with the Ops session.
5. **Technician frame.** The 34 rem phone column on wide screens now includes the header, so the header is inside the frame, not across the page.
6. **Ops** is light. Ink Night is only on the first page; the Ops board uses the `.ink-night` class when its session turns it on (task 23).
7. **Sheet motion.** The exit (200 ms) plays only where motion is allowed and the browser reports it; the owner of the sheet is told when it ends, so state changes are 200 ms late in that case. With reduced motion, or no `matchMedia`, close is immediate.
8. **Bright sun** has its own indigo and teal values to stay at 7:1.
