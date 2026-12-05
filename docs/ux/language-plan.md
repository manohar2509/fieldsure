# Language: native script pages and the language settings (review and plan, 5 Dec 2026)

Status: phase 1 built on branch `codex/ops-overview-v2` (5 Dec 2026) after the owner chose: two settings, native script default with Roman one tap away, phase 1 scope, phase 3 planned after the demo, native review before use. Phases 2 to 4 are not built. Same method as the other screens: review, plan, owner decides, build, test.

## What I saw

Checked as Ravi (technician) on a 390 px phone with Hindi chosen, and in the code.

| # | Finding | Where |
|---|---|---|
| 1 | "Hindi" is shown in Latin letters ("Aaj ka kaam", "Lene ke liye khaali"). Only the confirm phrase is in Devanagari or Telugu script. A technician who reads Hindi or Telugu script but little English or Latin gets almost nothing he can read. | `core/copy.ts`, `docs/ux/language-support.md` section 2 |
| 2 | Latin script was chosen on purpose ("the way technicians type and read on a phone", `docs/ux/native-review-list.md`). That is true for many people, but it was never tested with technicians who do not read English, and it is the only choice offered. | same |
| 3 | The profile page ignores the chosen language. It is all English for a Hindi or Telugu user: "Change language or phone", "Can do", "Cannot do", the role badge, the roles. `Profile.tsx` uses no copy keys. | `components/Profile.tsx` |
| 4 | The profile page is 1,502 px tall on a phone with 13 read-only rows (email, employee code, territory, depot, limit...). The only things a technician can change, language and phone, are at the very bottom. | profile screen |
| 5 | The language control is a small select (15 px text) with names like "हिन्दी + English". The "+ English" is confusing: it names the mix, not a choice a person makes. | profile screen |
| 6 | The first-run picker prompt is in Latin ("Apni bhasha chuniye") before the person has chosen anything, so a person who cannot read Latin cannot read the question. The buttons themselves (20 px, own script) are fine. | `FirstRun.tsx` |
| 7 | Page language tags are `hi-Latn` and `te-Latn`. Browsers then pick fonts and line breaking for Latin. Native script text would get the wrong settings. | `LANG_ATTR` in `copy.ts`, `App.tsx` |
| 8 | Headings use a negative letter spacing (`--track-title: -0.015em`) and a tight line height (1.25). That squeezes Devanagari and Telugu conjuncts and clips tall Telugu marks. | `styles/tokens.css`, `base.css` |
| 9 | The read-back, the one text a technician must verify, comes from the server in Latin script. The server accepts only `hi-en`, `te-en`, `en` and matches the spoken read-back against Latin "critical strings". | `domain/readback.py`, `workflows/auth.py`, `understanding/phrases.py` |
| 10 | A language change is a session boundary: it closes live sessions and confirmation windows (`docs/ux/language-preference-fencing.md`). A quick switch must not be careless about that. | Core |
| 11 | Ops is English only, by design. Manager has all three languages. | Ops and Manager screens |

What works: the first-run buttons name each language in its own script; the technician and manager screens are fully keyed (`copy.ts` has the same keys in all three languages, checked by a test); fonts fall back to the device's Noto, Kohinoor and Nirmala.

## Should the pages be in Hindi and Telugu script?

Yes, for the technician, and for the manager as a choice. Reasons:

- The technician is the person who may not read English. Voice carries the work, but the screen is where the order, the read-back and the "Waiting for the manager" state are checked.
- Many technicians read Latin Hinglish well, because that is how they write messages. Taking it away would be a loss for them. So it must be a choice, not a replacement.
- The two things are different. The language the agent speaks and the read-back uses is a server setting and a session boundary. The script the screen is written in is only how text looks. Keeping them apart means switching script is instant, safe and never closes a voice session.

## Design

### Two settings, kept apart

| Setting | Values | Stored | Effect |
|---|---|---|---|
| Language (exists) | Hindi, Telugu, English | server (`users.language`) | what the agent speaks, the read-back templates, number words. A session boundary when it changes. |
| Script (new) | Native script, or Roman letters (Hinglish) | this device (`fieldsure.prefs`), no server change | how every screen text is written. No session effect. |

For English the script setting does not apply. Default for Hindi and Telugu becomes native script, because the person who cannot read Latin cannot fix the setting. Roman letters stay one tap away.

### Copy

- Add two native-script copy sets, `hi` (Devanagari) and `te` (Telugu), with the same keys and the same typed check as today. The technician set is about 140 strings (`native-review-list.md`); the manager and shared sets add about 280.
- Roman sets stay as they are.
- Part names, work order ids, serial numbers and rupee figures stay as they are. Numbers use Latin digits, as the read-back does.
- A native speaker must review every string before it ships. I can draft, I cannot approve.

### Typography

- Page `lang` becomes `hi` or `te` for native script, so the browser picks the right font and line breaking.
- For `:lang(hi)` and `:lang(te)`: no negative letter spacing, line height 1.5 or more for headings, text sizes one step up for body copy below 16 px, and the font stack puts Noto Sans Devanagari and Noto Sans Telugu first.
- Tested at 320 and 390 px with the longest strings, because Telugu runs about 20 percent longer than English.

### Language settings, redesigned

- First run: a three-language prompt above the buttons ("भाषा चुनें · భాష ఎంచుకోండి · Choose language"). Buttons name the language in its own script, with a short greeting underneath ("नमस्ते", "నమస్కారం", "Hello"). Then a second small question: "Write it in: हिन्दी लिपि / Roman letters".
- Profile: a short page. Top: name, role, status. Next: a "Language" card with three large radio cards and the script choice under it. Next: phone. Then one folded "My details" for the 10 read-only rows. About 600 px instead of 1,500 px, all translated, with the role badge translated too.
- Header menu: a one-tap script switch (अ / A) for the person who needs it now, since it has no side effects. Changing the spoken language stays in Profile, with the existing confirmation that it ends the current session.
- Save button stays visible; the language change shows what it will do ("This ends the current call") before it is saved.

## Phases

| Phase | What | Needs |
|---|---|---|
| 1 | Script setting, `hi` and `te` copy for technician screens, profile, first run and login, typography rules, settings redesign. Read-back stays Roman on screen, with the confirm phrase already in native script. | Web only. No server change. Native review. |
| 2 | Manager screens in native script. | Web only. Native review. |
| 3 | Native-script read-back text and matching. The server writes the read-back in Devanagari or Telugu, and the match against what the agent says must work when the transcript comes back in either script (the language study found the model's transcript changes script from run to run). | Change request (`readback.py`, `phrases.py`, language codes). Real-Postgres tests, live voice runs, native review. Safety critical: no shortcut. |
| 4 | Ops in Hindi and Telugu, only if Ops staff ask. | Web only. |

The one honest gap after phase 1: the read-back card still shows Roman text. The voice reads it aloud, the confirm phrase beside it is in native script, and phase 3 closes it. Until then I would not claim "fully in Hindi and Telugu"; I would say "screens in Hindi and Telugu script, read-back spoken in your language".

## Checks when built

Copy parity test for the new sets; a test that no string in the native sets is Latin letters except part names, ids and units; script switch does not touch the session (no voice restart, no request); language change still fences sessions; contrast and tap size on the radio cards; 320, 390, 768 px with the longest Telugu strings, no clipped marks or overflow; profile height; every state of the first-run picker; Hindi, Telugu and English in a real browser with the device fonts.

## Open points for the owner

1. Go with two settings (language on the server, script on the device), native script as the default for Hindi and Telugu?
2. Phase 1 scope: technician, profile, first run and login. Manager in phase 2?
3. Phase 3 (native read-back) is a safety-critical change request. Approve planning it now, or leave it after the demo?
4. Who reviews the Hindi and Telugu wording? The strings will not ship without a native reader.

## What phase 1 built

- Two settings kept apart. Spoken language stays on the server. Script (`native` or `roman`) is a device preference in `fieldsure.prefs`; changing it never calls the server and never touches a voice session. English has no script choice.
- `core/copyNative.ts`: Hindi in Devanagari and Telugu in Telugu script for every string a technician reads, laid over the Roman sets. Keys with no native wording (manager and dashboard words) keep their Roman form, and a manager never gets native script, so one screen never mixes the two.
- Tests: the native sets have the same keys and arities as English, cover every technician key, contain no Latin letters except FieldSure, Google, https and the Roman confirm hint, and keep the same numbers as the Roman words.
- Page `lang` is `hi` or `te` for native script and `hi-Latn` or `te-Latn` for Roman. CSS for `[lang="hi"]` and `[lang="te"]` removes negative letter spacing, raises line height (1.6, Telugu 1.7) and puts the Noto Devanagari and Telugu fonts first.
- First run: the language question is asked in all three languages at once, then a second question for Hindi and Telugu: write the screens in own script or Roman letters.
- Sign-in page: three language buttons (हिन्दी, తెలుగు, English) above the sign-in text, which then follows the choice. The headline and example card stay English.
- Profile: who I am, then three large language cards, the script cards, the phone, Save, and the read-only rows folded under "My details". Role, status and every label are translated. About 850 px on a phone, down from 1,500 px.
- Settings sheet (technician menu): a script row next to the language row.
- Confirm phrase: native phrase in the line, Roman phrase as the hint. Core already accepts both (`phrases.py`).
- Not changed: the read-back text on the ReadbackCard is still server written in Roman letters (phase 3).

Checked in a browser at 390 and 320 px: login, first run, home, a job, profile in both Hindi and Telugu, no sideways scroll, no console errors. Web 700 tests pass.

Not verified: a native reader has not read any wording. Real devices may lack Noto Sans Devanagari or Telugu and use the system font; test on the demo phone.
