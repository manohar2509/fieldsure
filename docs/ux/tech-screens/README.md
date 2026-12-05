# Technician screens: what was built and how it differs from the mockups

Screenshots (2x) in this folder, each at 375x812 and 1280x800: `home`, `home-needs-you`, `home-empty`, `home-loading`, `home-error`, `job-listening`, `job-heard`, `job-draft`, `job-not-sure`, `job-blocked`, `job-waiting`, `job-waiting-long`, `job-readback`, `job-saved`, `job-paused`, `job-reconnecting`, `job-mic-denied`, `job-offline`, `first-run-language`, `first-run-mic`, `profile`. No sideways scroll at either size on any of them.

How they were taken: local Core on a throwaway Postgres, Vite, the fake voice server, demo login Ravi, a headless Chrome. Job and draft states that need server data (a manager wait, a read-back, a saved receipt, an empty or failing list) used mocked REST answers in the browser, so they show the screen, not a real server run. Paused, not-sure, blocked and reconnecting used a stand-in voice socket that sends those server messages. Mic denied used a browser with no microphone permission. The read-back and saved shots have the voice off, so the band says "Mic off".

## Deliberate differences from `mockups/technician.html`

1. **No action timeline on the job screen.** The mockup shows steps (part found, contract, stock, limits). The agent action list exists but is read by the manager and Ops screens only. It is not placed here. The draft card, the findings reasons on the waiting card and the receipt rows carry the same facts.
2. **No "Checking" state.** `LiveState` has it, but the voice socket sends no tool-in-flight signal, so it would be a guess. It is never shown. Needs a server message (research item UI-16).
3. **Job card has no repeat-repair flag and no equipment model.** The job list answer has only the serial number and the phase. The repeat flag is a draft finding, and fetching a draft per card would be a request per job. The flag shows on the waiting card as the reason. A list field is needed to show it on the card.
4. **No time of request, no manager name** on the waiting card. The server does not send them. The counter starts when the screen shows, on the phone's clock.
5. **Header has no live dot.** The band under the header is always visible and says the same thing.
6. **Heard card shows the last finished thing said**, not a confidence. The uncertain number is highlighted only when the server asked to clarify.
7. **Read-back card** keeps the server's full text under "What was read out". The ring has a visible "sec left" label. The confirm button is pinned in the action bar, not inside the card.
8. **Waiting:** while the mic is off the pinned button is "Other job" (no START). With the mic on it stays STOP and "Other job" is a quiet button in the card.

## Settings

- Removed from the profile sheet: **Noisy place**. Nothing reads it. The stored value is still in `localStorage` and the prefs type, unused.
- **Vibration** shows only where `navigator.vibrate` exists, labelled "Vibration (Android only)".
- Added one line each: settings are for this phone; language follows the account.
- Microphone mode, Sounds, Bright sun and Language do something and stay.
