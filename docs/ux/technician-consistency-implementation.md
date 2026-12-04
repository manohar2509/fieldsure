# Technician consistency implementation checkpoint

4 December 2026. Baseline `origin/main` at `ead28ae`. Implementation branch:
`codex/technician-consistency`, isolated from the original checkout. The owner
requested implementation of the reviewed plan, including invitation email.
The owner subsequently requested publication to main: the complete feature
history through `c3ea5cf` is integrated into `origin/main`. New agents start from
origin/main. This records local validation, not a staging release or remote CI result.

## Implemented

### Language and profile

The saved language is read on the server when every Live session opens, including
reconnect, renewal and microphone-mode changes. The hardcoded Hinglish greeting
is removed. The session context makes English, Hindi with English technical
terms, or Telugu with English technical terms authoritative for greetings,
clarification and recovery. English part names do not change this default.
Server read-back templates remain verbatim and authoritative.

Onboarding awaits the preference save before moving on. Both onboarding and
Profile share one save guard and saving/error state, so two selections cannot
race. A failed save is visible and retryable. Language changes close the old
server session and confirmation windows atomically before writing preferences.
A commit already holding its session lock finishes first; the new language does
not undo it. Same-language and phone-only updates do not close sessions.

If voice was active, the Web client stops capture before saving and starts a
fresh session for the same job after success. Explicit Stop, Back, sign-out,
another Start, or unmount during the save prevents an unwanted restart. Old
confirmation cards are disabled during the change. A stopped session stays off.

A compact FieldSure header with avatar/profile access is present during every
onboarding step, on home and on the job. Profile shows the person's name, role,
language, settings and Sign out. The bottom action area no longer carries the
onboarding sign-out button. Hindi/Telugu picker labels use their native scripts
consistently. The shared menu and settings sheet support keyboard movement,
Escape, focus trapping and focus restoration without stealing focus on live
updates. Header padding respects the phone safe area.

### Hands-free controls

Microphone mode is an explicit device preference: hands-free continuous listening
or push-to-talk. The noisy-place preference no longer forces push-to-talk.
The selected mode is in the initial WebSocket hello; no temporary listening
session is opened before switching to the selected mode.

| Spoken control | English | Hindi | Telugu |
|---|---|---|---|
| Pause listening | pause listening; pause voice | sunna band karo; awaaz pause karo | vinadam aapu; voice pause cheyyi/cheyi |
| End voice session | end voice session; end session | voice session band karo; session band karo | voice session aapey; session mugincu |

Native-script equivalents are also recognized by the deterministic parser.
The parser uses explicit whole utterances only. Questions, quotes, negations,
partial transcripts, delayed speech and generic stop/cancel phrases do not end
the session. A command needs a current fresh speech burst. The server closes the
window and session, flushes playback, and sends the new `session_control` message.
The browser releases capture and playback, cancels reconnect and displays the
paused/ended state. Resume requires Start and a fresh server session.

These actions do not cancel a repair, consume stock or undo a saved receipt.
Existing commit work is allowed to finish. Initial microphone permission and
Start still need the technician's action before hands become occupied. There is
no always-on wake word, background-listening promise or headset-button claim.

### Long sessions and sign-out

The Web client now renews its 15-minute access JWT one minute before expiry,
checks again on returning to the page, and retries transient network failures.
A rejected refresh returns to sign-in. The access token stays in memory.
Services are keyed by account identity, not each refreshed token: renewal keeps
the mounted job and voice controller. A replacement event stream reloads the
current snapshot to recover approval/receipt events missed during rollover.
Preference responses arriving during refresh cannot be rolled back by an older
profile snapshot, including a change from A to B and back to A.

Refresh calls share an in-flight request. Sign-out clears private views and
stops voice immediately, drains or times out that request, then revokes the
latest cookie. A new sign-in is not offered until logout completes; failure
shows a retry action. Auth requests have bounded timeouts. Late refresh state
cannot restore a signed-out user, and sign-in callbacks are guarded against
unmounts and duplicate Google/demo attempts. Startup network failure has a
retry screen instead of staying on Opening forever. The database locks refresh
rows so one token cannot produce two successors concurrently.

### Invitation email

Account creation and mail delivery are reported separately. `invite_email_sent`
remains compatible; `invite_email_status` is disabled, accepted, failed or
unknown. Accepted means SMTP acceptance, not confirmed inbox delivery. Network
uncertainty during transmission is reported as unknown, not a false success.
SMTP uses verified STARTTLS on 587 or implicit TLS on 465, validates configuration
and public links, and logs sanitized failures without credentials or message bodies.

Ops sees the actual outcome and can copy the sign-in link or resend for an
existing invited account. Resend is Ops-only, rejects active/disabled/unknown
accounts, uses a serialized durable 60-second cooldown and records attempts and
outcomes in audit. It never provisions another account. A lost HTTP reply
reloads People and tells Ops to check the list before creating another invite.
Email notification retries are separate from the business ERP outbox.

Deployment scripts preserve existing non-secret mail configuration on subsequent
deploys. They pass SMTP host, port, sender and the public Web origin; credentials
are bound from environment-specific Secret Manager secrets, never build
substitutions. An explicit SMTP_ENABLED=false disables mail. Local HTTP
localhost URLs from a developer's .env are not sent into Cloud Build. Hosted
origins reject loopback and malformed ports. Mail configuration and secret
versions are checked before database migrations. A new owner-run setup-mail.sh
prepares the two credential secrets and Core's access; it was not run here.

## Verification

| Check | Result |
|---|---|
| make lint | Passed, Ruff and mypy (115 Python source files) |
| make test | 793 passed, 241 deselected; no real database tests in this target |
| Database and ERP selection | 241 passed on local Postgres 16 and fake ERP transports |
| Web lint, formatting and TypeScript | Passed |
| Web tests | 323 passed in 42 files |
| Web production build | Passed |
| Deployment scripts | Shell syntax and stubbed deployment tests passed; no cloud mutation |
| SMTP | TLS and authentication using the supplied local credentials passed; no message sent |

The enterprise-auth test module now has the integrity marker, so its real
Postgres cases are correctly separated from make test. Existing upstream
pytest/FastAPI/ADK deprecation or experimental-store warnings remain.

Real-Postgres tests include both lock orders for language change versus commit,
voice and tap confirmation, same-receipt replay, new read-back/window binding,
concurrent invitation retry and concurrent refresh consumption. Fake-model tests
cover the actual server-message/browser stop paths and invalid command inputs.

### Real Gemini audio smoke

The test used the actual local Core HTTP/WebSocket routes, an isolated migrated
and seeded Postgres database, ADK, gemini-3.8-live in asia-south1 through ADC, and
macOS synthesized speech (Geeta, Lekha and Samantha). Agent Engine history was
in memory. This is clean synthetic audio, not native-speaker or noisy-site evidence.

Seven runs with the corrected audio harness emitted audio and greetings matching
the selected language: three push-to-talk runs (one per language), three
continuous-input runs (one per language), and one extra Telugu continuous run.
Controls triggered in all three push-to-talk runs. In the first continuous batch,
Hindi end and English pause triggered, while the Telugu clip was transcribed as
“Work order pause chey” and deliberately did not match a session command. The
extra Telugu run using the UI-taught “Vinadam aapu” triggered pause. Thus controls
triggered in six of these seven runs; do not describe this as universal speech
accuracy. No repair was committed by these command-only probes.

An earlier valid Telugu transcript “Voice pause cheyi” exposed a spelling absent
from the exact parser. That equivalent was added with a regression test. Early
probe attempts that stopped sending microphone frames during the greeting were
not representative of browser continuous capture; they are not counted above.
No full financial hero-flow, plant-room noise or real-speaker gate was passed by
these greeting/session-control runs.

### Browser checks

Real headless Chromium against local Core/Vite exercised fresh Ravi onboarding,
saved Telugu/English selection, microphone permission/practice, profile settings,
sign-out, Ops sign-in, invitation creation and the disabled-mail outcome with a
correct local public login link. No browser page errors were observed. Onboarding
and profile were inspected at 375 px. Settings and the job screen had no horizontal
overflow at 360, 375, 768 and 1440 px. The job header retained profile access.
These viewport checks do not replace physical Android/iPhone, lock-screen,
incoming-call, speaker-echo or headset tests.

## Still required before rollout

1. Main publication is complete under the owner's explicit instruction. Fetch
   origin/main for new work; the original local checkout was left untouched.
2. Provision SMTP secrets and authorize a staging deployment separately. Deployment,
   seed-staging, promote and live email sending were not performed by this task.
   Staging therefore still runs its earlier code/configuration.
3. With a named consenting recipient, prove SMTP acceptance, inbox/spam receipt,
   the deployed link and invited Google Sign-In. Local credential authentication
   cannot prove delivery. No arbitrary recipient was used for a test email.
4. Run the financial hero flow with real speakers in all three languages, then
   phone/headset/noise and long-manager-wait rehearsals. Record denominators and
   failures, especially transcription of pause/end phrases.
5. Native-script screen catalogues and additional languages remain gated on
   reviewed translations, number/unit/negation parsing, operation read-backs,
   confirmation phrases and audio tests. This release fixes English, Hindi-English
   and Telugu-English consistency; it does not add Tamil or claim all Indian
   languages. The existing language study remains the expansion checklist.

The historical plan is in technician-consistency-plan.md. Concrete frozen-interface
changes were recorded before edits as CR18b/19/20. No schema baseline, money,
approval or commit authority was weakened. Optional near-confirm hints from
CR18 were not added; the model's unsupported hint instruction was removed.
