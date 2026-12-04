# Technician language, profile and hands-free consistency

Historical planning review. Implementation status and measured limits are in
[the implementation checkpoint](technician-consistency-implementation.md).

4 December 2026. Planning review against `origin/main` at `ead28ae`.
Branch: `codex/technician-consistency-plan`. Product code is unchanged.

The owner reported selecting Telugu-English but hearing Hinglish, missing profile
access on the technician page, and difficulty using start/stop with occupied
hands. The requested outcome is one consistent app experience. This document
records the findings and proposed build order; it does not approve pending frozen
interface changes or declare live acceptance passed.

## 1. Findings from the current path

| Step | Current behavior and evidence | Consequence |
|---|---|---|
| Choose language | `FirstRun.tsx` calls `onLanguage` and immediately advances to microphone setup. `Tech.tsx:changeLanguage` starts a preference request without awaiting it or displaying failure. | The next screen can still use the old language; a failed save has no recovery. This is a code-level risk, not a reproduced network failure. |
| Save profile | `workflows/auth.py` accepts only `en`, `hi-en`, `te-en`. `db/repo/auth.py:update_my_preferences` updates both `users.language` and the technician's `preferred_language`. | The preference is stored, but storage alone does not configure the voice session. |
| Render UI | `CopyProvider` selects the signed-in user's catalogue. Hindi and Telugu copy are romanised. Onboarding language buttons use native script; the settings picker uses English language names. | Script and labels differ between entry points. Native-script labels do not imply a native-script interface. |
| Start voice | `voice/socket.py:resume_summary` explicitly instructs a new session to greet in Hinglish. `new_live_session` sends job context without the technician's language. | This directly explains the wrong-language greeting, even after a successful Telugu selection. |
| Continue voice | `voice/prompt.py` tells Gemini to mirror the speaker and supplies Hindi examples. No authoritative preferred language is injected. | Later speech can follow detected input rather than the selected preference. The exact frequency needs live measurement. |
| Change language in a live session | `Tech.tsx` updates the UI profile; it does not renew the voice session for the new language. | UI, conversation and read-back can disagree within one session. |
| Read-back | Core selects server templates using the stored user language; authorise, cancel, completion and credit note have language templates. | Read-back and conversational speech use different language-selection paths. Read-back wording and critical fields remain safety-controlled. |
| Profile | `App.tsx` excludes technicians from the shared shell header and `UserMenu`. `TechHeader` has a generic menu; onboarding has a bottom sign-out button and no header. | Profile is absent by design, and account access moves between screens. |
| Hands-free | Continuous listening exists. `useVoice.ts` and `Tech.tsx` change to push-to-talk when `noisyPlace` is enabled. `VoicePanel.tsx` supports tap-to-toggle and hold-to-talk. | Noise is incorrectly coupled to the user's ability to touch the screen. There is no explicit voice pause/end control path. |

This is source tracing across UI, profile persistence, session creation, prompt,
read-back and controls. No live Gemini, staging UI or real-phone run was performed
for this review. Earlier measurements are in `language-support.md` and the runbook;
they must not be presented as new end-to-end acceptance.

## 2. Proposed language contract

1. The saved profile language is the default for the greeting, ordinary replies,
   recovery messages and server read-back. A few English part names or numbers
   must not silently switch the conversation to English or Hindi.
2. Use the same picker and names everywhere: `తెలుగు + English`,
   `हिन्दी + English`, `English`. Explain that the first two allow natural
   code-mixing. Avoid the inconsistent nicknames Tinglish/Tenglish in controls.
3. Save selection before advancing onboarding. Show saving, saved and a localized
   retryable error. A failed save leaves the previous selection authoritative.
   Reload and sign-in must show the persisted selection.
4. Read the technician's language on the server when constructing every Live
   session, including reconnect, renewal and mode change. Inject it as trusted
   session context. Do not accept a model-provided language as profile authority.
   Prefer the existing repository lookup and internal summary over adding a new
   public job-context field solely for this purpose.
5. Remove the hardcoded Hinglish opening and make general prompt examples
   subordinate to the selected language. Keep read-back verbatim. Verify any
   optional model language setting against the pinned ADK/model; it is not a
   substitute for explicit session instructions.
6. While a session is open, show that a language change requires a fresh voice
   session. Save, then close old playback/windows and renew on the same job using
   existing session fences. If a commit is already running, let it finish and
   recover its receipt before renewal. Never reuse or translate an old window.
   A stopped session must stay stopped after a preference change.
7. In the first release, a spoken request to switch language asks the person to
   use Profile; it does not silently modify the account. Voice-driven preference
   changes can be designed later with explicit server handling.

The language part of change request 18 already covers first-turn context. Review
and approve its concrete scope before implementation where frozen interfaces are
involved; keep its separate near-confirm hint proposal distinct.

## 3. Native languages and script

Language, screen script and code-mixing are different choices. Telugu speech is
already part of the product scope; the current screen is romanised Telugu-English.
The bug is the selected language failing to govern the voice.

First stabilize the existing English, Hindi and Telugu experience. Then add an
optional native-script display for Hindi and Telugu, with reviewed translations,
readable fonts, line wrapping, numerals and screen-reader language tags. Keep the
language and script choices separate in the design. An additive script preference
or new accepted language code needs its own API/change-request review; do not
overload `te-en` to mean both a new language mode and a new script.

Retain English technical part names and clear numeric quantities. Native-script
read-back wording must be reviewed with the operation phrases, number parser,
negations and confirmation matcher together. Do not let Gemini freely translate
the safety read-back.

Additional languages should enter the picker only after the whole transaction
path is ready: copy, number/unit parsing, fractions, aliases, negations,
confirmation phrase, all operation read-backs, native review and audio tests.
The existing language study suggests Tamil as a candidate for a pilot, not an
already supported language. Select the next language from technician demand and
available reviewers. The model's multilingual ability alone is insufficient.

## 4. One header and profile pattern

Use a compact top header on onboarding, technician home and the job screen:

`FieldSure / job back action                 avatar + name + chevron`

The account button opens Profile: name, role, chosen language, language settings,
and Sign out. Keep job/asset identity and live microphone state immediately below
this header on the job screen, using the existing design tokens and comfortable
technician touch targets. Reuse shared account-menu behavior; localize its labels
instead of copying the English-only `UserMenu` into another component.

Move sign-out out of the bottom primary-action area. The bottom remains for the
current work action. Device settings (hands-free/push-to-talk, sound, vibration,
bright sun) are reachable from Profile as a clearly named section. Account and
device settings should have the same entry point on every technician screen.
Managers and Ops retain their role-specific navigation with the same account
affordance; they do not gain access to other roles.

Signing out stops microphone capture, clears playback and reconnect attempts,
ends the session and clears private cached views. Signing out never claims to
cancel a transaction already committed. Preserve the draft/receipt on the server.

## 5. Work with occupied hands

| Situation | Proposed behavior |
|---|---|
| Before work | Sign in, choose job and start once while hands are available. Explain microphone access and show listening status. |
| Hands occupied, headset on | Continuous listening: requests, clarifications, corrections, manager decision, read-back and fresh confirmation need no repeated touch. |
| Noisy place | Recommend a close-talk headset and offer push-to-talk; do not force it from a noise toggle. Preserve the technician's explicit mode choice. |
| Pause conversation | Design distinct localized phrases for pause listening, end voice session, cancel repair lines and interrupt speech. Generic “stop” must never cancel a repair. |
| Paused | Show a clear paused microphone state. If capture is truly stopped, resume requires a tap or a separately validated hardware mechanism; the app cannot hear a wake word through a stopped microphone. |
| End session | Close capture/playback and prevent reconnect; keep the draft. An interrupted or uncertain confirmation closes without committing. |
| App hidden, phone locked, call or headset disconnect | Show the actual state on return, recover from Postgres, close old confirmation windows and require fresh read-back. Do not promise background listening or headset-button support without device tests. |
| Very noisy confirmation | Retry once, then offer tap fallback. If hands are unavailable, wait until the technician can safely tap; never weaken confirmation to a bare yes. |

Do not build an always-on wake-word service in the first release. A browser needs
microphone permission and audio activation; foreground behavior must be tested
on Android Chrome and iOS Safari. A headset button is a later device experiment,
not a guaranteed web control. Voice pause/end requires a server-side reducer
action and a reviewed command grammar, not just a prompt telling the model to
say it stopped. Add a concrete protocol CR before changing frozen messages.

## 6. Build order and review boundaries

| Order | Area | Deliverable | Gate |
|---|---|---|---|
| 1 | Web + Voice | Persisted-language flow, trusted session language, correct first greeting and safe language-change lifecycle | Resolve language scope of CR18; three-language end-to-end audio replay |
| 2 | Web | Shared technician header/profile throughout onboarding, home and job; localized account/settings controls | Mobile visual and accessibility checks; no extra top/bottom competing actions |
| 3 | Web + Voice | Separate noise preference from interaction mode; truthful listening status | Hands-occupied rehearsal and noisy-input measurement |
| 4 | Voice + Web | Deterministic pause/end controls, localized command grammar, lifecycle UI | Concrete CR if protocol changes; confusion/negation and stale-window tests |
| 5 | Core + Voice + Web | Reviewed native-script option for existing languages | Translation review, API preference decision, layout and critical-field audio tests |
| 6 | All relevant owners | One additional language pilot | Full language readiness checklist, native speakers and measured conditions |

Use one branch/worktree per implementation area. Merge Core, Voice, Worker if
needed, then Web, with the full checks after integration. This planning task does
not start parallel implementations, provision resources or deploy.

## 7. Acceptance before calling it consistent

- Fresh account chooses Telugu: save succeeds, all subsequent onboarding text is
  Telugu-English, first greeting is Telugu, request/clarification/approval wait,
  read-back, confirmation and receipt are consistent. Repeat for Hindi and English.
- Failed/slow preference save, reload, sign-in, reconnect, mode change and token
  refresh preserve the saved language. English part names do not cause a switch.
- Changing language during read-back closes the old window and playback. An old
  “confirm” cannot commit; the new read-back must finish. Test commit already in
  progress separately and recover exactly one receipt.
- Profile is visible on every onboarding step, home, job, waiting, read-back and
  saved states at 360/375/768 px and desktop, with long names and native script.
  Keyboard focus, Escape, outside click, accessible labels and large targets work.
- Sign-out from every screen releases capture and prevents reconnect. No account
  data appears after a second person signs in on the same device.
- With hands off after Start, complete the full hero flow and a correction using
  a headset. Test pause/end versus “cancel gas”, bystander speech, negated commands,
  noise, dropped connection, background/lock and incoming-call recovery.
- Run lint/unit tests, real-Postgres confirmation/fence tests, Web lint/tests/build,
  then real Gemini audio replays and native-speaker review. Record denominators,
  device/browser, noise conditions and failures; automated text tests alone cannot
  prove the spoken language is correct.

## 8. External constraints checked for this plan

- [Google language and voice configuration](https://docs.cloud.google.com/gemini-enterprise-agent-platform/models/live-api/configure-language-voice)
  and [Live best practices](https://docs.cloud.google.com/gemini-enterprise-agent-platform/models/live-api/best-practices):
  use explicit language guidance; verify model-specific settings through the pinned adapter.
- [MDN microphone access](https://developer.mozilla.org/en-US/docs/Web/API/MediaDevices/getUserMedia):
  microphone capture needs permission and a secure context.
- [MDN Web Audio best practices](https://developer.mozilla.org/en-US/docs/Web/API/Web_Audio_API/Best_practices):
  prepare for browser autoplay restrictions and user-controlled audio activation.

These references describe platform behavior. They do not establish FieldSure
language accuracy, background capture reliability or successful hands-free use.


## 9. Validation of this planning branch

`make lint` passed (ruff and mypy, 114 source files). `make test` passed:
725 tests, 221 deselected under the target's non-integrity/non-ERP selection.
Existing dependency deprecation/experimental warnings remain. Product code was
not changed, so no new Web build, database suite or live audio result is claimed.


## 10. Invitation email reliability, added 4 Dec 2026

The owner reports invited people do not receive email despite SMTP credentials
being supplied. This belongs in the same consistency plan: Ops must see the
actual outcome, and the invited person must reach the same deployed login app.

### Verified configuration and code path

- Read-only check of the local gitignored `.env`: all six keys are present:
  `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD`, `SMTP_FROM`,
  `APP_PUBLIC_URL`. Values and credentials were not printed or copied here.
- Read-only `gcloud run services describe` for `fieldsure-core-staging` in
  `vaani-field-copilot-2026`, `asia-south1`: none of those six environment keys
  is configured on the service template at review time. This establishes the
  staging configuration gap; it does not test credential validity or an inbox.
- `platform/email.py:make_email_notifier` returns `NoopEmailNotifier` without
  `SMTP_HOST`. That implementation returns false and sends nothing. Credentials
  on a developer's machine are not automatically available in Cloud Run.
- `infra/gcp/submit.sh` and `deploy.sh` do not wire SMTP settings or the public
  app URL into Core. Configuring them manually alone would leave future deploys
  capable of removing the configuration.
- `build_invite_login_url` defaults to `http://localhost:5173`. Without
  `APP_PUBLIC_URL`, a future staging email would send an unusable local URL.
  The browser's copy-link action independently uses the current web origin.
- `admin.py:invite_admin_user` commits the account first, then calls SMTP
  synchronously and returns `invite_email_sent`. SMTP exceptions are caught,
  logged and reduced to false. Account provisioning can succeed while mail fails.
- `OpsTeamPanel.tsx:handleInvite` discards `invite_email_sent`; its outcome card
  says the account can sign in and offers a link, without showing whether the
  email was attempted or accepted. An account status of Invited is not delivery
  status. There is a copy-link action but no resend endpoint/action.
- The sender always uses STARTTLS, despite the adapter docstring mentioning SSL.
  Validate configured transport explicitly; port 465 needs a different transport
  from the current port-587 path.

For staging, absent SMTP configuration explains why the current app sends no
invitation email. Local non-delivery remains unverified: a `.env` file existing
on disk does not establish that the running Core process loaded it. The notifier
is created at application startup. No email was sent, no SMTP login attempted,
no cloud configuration changed and no inbox access was claimed in this review.

### Proposed implementation

1. Worker/platform owner: wire SMTP host/port/from and the environment's public
   web URL into Core deployment configuration. Bind SMTP credentials through
   Secret Manager; do not copy passwords into build substitutions, logs or git.
   Set staging links to the deployed web origin and validate https outside local
   development. Preserve these settings on every deployment. Provisioning or
   deploying remains a separate owner-authorized action.
2. Core owner: validate configuration and expose a sanitized Ops-visible state
   distinguishing disabled, attempted, accepted by SMTP, and failed. Acceptance
   by SMTP is not proof of delivery to an inbox. Keep account creation successful
   if email fails, with a clear outcome; do not ask Ops to create the user again.
3. Web owner: show “Account created; email accepted by the mail server” or
   “Account created; email could not be sent” with copy-link and recovery actions.
   Include the invited address, use consistent language naming, and preserve the
   normal Google Sign-In/role-isolation flow. Never display raw SMTP errors.
4. Core owner: add an Ops-only resend action for an eligible invited account,
   with throttling and audit. Reuse the same account, sender and canonical public
   login link. Do not resend to disabled users or recreate an existing identity.
   Add a concrete change request for the frozen `docs/api.md` request/reply shapes
   before implementation. Any durable attempt storage needs an additive migration
   and review, rather than changing the schema baseline silently.
5. Handle SMTP timeout/unknown outcomes explicitly. A retry can send a duplicate
   email even though account creation is unique; do not promise exactly-once mail.
   Start with clear manual retry and bounded transport timeouts. If automated
   retries are needed, design a separate notification delivery record/queue path;
   do not repurpose the business-operation ERP outbox.
6. Use one invitation template with a clear subject, sender, role, correct link
   and instruction to sign in with the invited Google address. Localize against
   the saved supported language after reviewed copy is ready. Never email tokens,
   SMTP passwords or generated account passwords.

Prioritize the deployment gap, correct link and visible outcome alongside the
language/profile fixes. Resend/retry follows the reviewed API contract. This
addition is a proposal, not authorization to deploy or send test messages.

### Acceptance evidence required

- Configuration tests distinguish local and staging URL, configured SMTP,
  disabled SMTP, incomplete credentials, TLS/auth failure, rejected recipient,
  timeout and SMTP acceptance; secrets never appear in output.
- API/UI tests prove account creation survives email failure, surfaces the result,
  and offers copy-link/resend without duplicate provisioning. Resend requires Ops,
  preserves account identity, rate-limits and rejects disabled/unknown recipients.
- Verify the deployed Core revision has secret bindings and the correct public
  app URL after a separately authorized deploy. Check running local Core has
  loaded configuration if the reported failure also occurs locally.
- With an explicitly chosen recipient and authorization to send, create one
  synthetic invite and record SMTP acceptance separately from recipient-confirmed
  receipt (including spam folder). Open the link and complete invited Google
  Sign-In in the correct role. Inspect sanitized service logs if it fails.
- Existing notifier tests use fake SMTP and do not demonstrate live mail delivery.
