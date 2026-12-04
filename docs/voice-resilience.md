# Voice resilience: silence, breaks, races and noise

Written 5 Dec 2026 on branch `claude/voice-resilience-d8e150`. Code: `services/core/voice/idle.py`, `services/core/voice/reducer.py`, `services/core/voice/gateway.py`. Tests: `tests/voice/test_reducer_idle.py`, `test_idle_policy.py`, `test_reducer_races.py`, `test_resilience_pg.py`, `test_noise_harness.py`. Noise harness: `eval/noise/`. No frozen file changed, so there is no change request. The browser protocol did not change (the pause uses the existing `session_control` message), so `apps/web/src/voice/protocol.ts` is untouched.

## 1. Silence

### What happened before
The reducer had one idle rule: 120 s after the last speech, model audio, tool call or domain event, it closed the session. Three problems:
- **It was silent and the browser retried it.** The close sent no `session_control`, so `useVoice` treated it as a dropped socket and reconnected after 1 s. Every reconnect opened a new Live session whose first turn is a greeting, so a technician who walked away got a new greeting every 2 minutes, for ever, each one a paid Live session. The manager wait (30 min limit) ended the same way.
- **Microphone frames did not count.** A dead microphone, a locked phone and a quiet room all looked the same.
- **No spoken check at all.** The agent never asked "are you there".

### What it does now
Pure reducer, no clock, no I/O. Numbers are in `IdlePolicy` (`idle.py`), read once by the gateway from the environment.

| Silence (quiet clock) | What happens |
|---|---|
| 25 s (`FIELDSURE_IDLE_NUDGE1_S`) | One server text turn: say one short gentle line, ask if they are still there, call no tool. |
| 60 s (`FIELDSURE_IDLE_NUDGE2_S`) | Second line: the draft is saved, a pause is coming, speak or tap the microphone. |
| 120 s (`FIELDSURE_IDLE_PAUSE_S`) | Closing line (draft saved and unchanged, tap the microphone to resume), then `SessionControl("pause")` and `CloseSession("idle_pause")`. The browser stops and does not reconnect. A closing line that never ends is forced after 12 s. |
| 8 s without frames (`FIELDSURE_MIC_STALL_S`) | Same checks, but the wording says no microphone audio arrives (check the microphone, phone not locked). |

Rules, each with a test:
- The quiet clock runs only while nobody speaks, the model is idle, no tool call runs, no window is open, no commit runs, no injection is queued, no renewal is due, and the phase is not `AWAITING_APPROVAL`. Any other moment restarts it. Our own spoken check does not restart it (otherwise 120 s of silence would never arrive).
- No check while the manager decision is pending. That wait ends only after the 30 min limit, now with a pause message (it was a silent close).
- At most two checks per silence; the second is at least 15 s after the first. The technician speaking starts everything again, and cancels a closing line.
- Push to talk gets no checks (silence is normal there) but still pauses. A committed job gets no checks.
- A check the model never finishes is given up after 20 s. A `playback_done` that never arrives (phone call, locked screen) stops holding the clock once the audio's own length plus 5 s has passed. It does not arm a window.
- A bad or non-growing environment value falls back to the defaults.

Not done: nothing tells the browser to show a "paused because of silence" banner. The existing pause message stops the session; the screen shows what it shows for a voice "pause listening". The wording of the three checks was not reviewed by a native Hindi or Telugu speaker; the model speaks them in the saved profile language.

## 2. Breaks: what the technician hears and sees, what survives

"Verified by" names the test, or says it is from reading the code only.

| Break | Technician hears and sees | What survives | Verified by |
|---|---|---|---|
| Phone or tab loses the network (socket closes) | Banner "reconnecting", retries after 1, 2, 4, 8, 16, 30 s while the page is visible; then one button. New session greets "resuming" with the draft items. | Everything in Postgres. The server closes the old session and its windows on the next `open_session`. | `test_resume_pg.py`, `test_a_reconnect_closes_the_open_window...` (new). The retry timing is from `useVoice.ts`, not tested here. |
| Gemini drops the Live stream | Short gap, one line "I'm back", no list of the draft. | Draft, phase, approvals. An open read-back window is closed and must be asked for again. | `test_reducer_connection.py`, `test_gateway.py`. |
| Live renewal (8 min, `go_away`) | Same as above, only at a safe moment (never during a read-back or a commit). | Same. Waiting-for-manager timer is kept across renewals. | `test_reducer_connection.py`. |
| Server restart | Socket closes, browser reconnects, new session. | Postgres. A commit that was running either committed (the new summary says so) or did not. A retry gets the same receipt. | `test_resume_pg.py`, `test_a_second_voice_confirm...` (new). The restart itself was not exercised. |
| Phone call or locked screen | Audio contexts suspend; the page resumes them when it is visible again. While suspended no microphone frames arrive: the stall check (8 s) and the pause (120 s) apply; a read-back that cannot play never arms and expires. | Draft. | Reducer part: `test_reducer_idle.py`. The browser part is from reading `audioEngine.ts`. |
| Tab hidden | Same. The browser waits for the page to be visible before it reconnects. | Same. | From `useVoice.ts`. |
| Microphone permission revoked or device unplugged | The track ends, the session stops with "mic lost", it is not retried while permission is refused. | Draft. | From `voiceSession.ts` and `useVoice.ts` (`NO_RETRY`). Not tested here. |
| Access token expires during a session | Nothing. The socket is checked once, at `hello`. | Session continues. A reconnect after expiry uses the services object built from the refreshed token, so it sends a fresh one. If the refresh fails, the server closes with 1008 and the browser retries six times, then gives up. | `test_socket.py` (bad token closes 1008). The refresh path is the web session's area and was not tested here. |
| Technician says "pause listening" or "end session" | Pause message, stops, no retry. | Draft. A commit that is already running finishes. | `test_gateway.py`, `test_reducer_races.py`. |
| Technician walks away | Two spoken checks, closing line, pause. | Draft and approvals. | `test_reducer_idle.py`. |
| The database is slow while the microphone keeps sending (50 frames a second) | Nothing visible. Before: after about 5 s the inbox filled, `put_nowait` raised and the whole voice connection died with 1011. Now: microphone frames are dropped first once the inbox is three quarters full; controls are never dropped. | Everything. | `test_a_flood_of_mic_frames...` (new). |

## 3. Races

All pass. The first group is the reducer with the fake Live source. The second runs the real save path on Postgres (`test_resilience_pg.py`).

| Race | Result |
|---|---|
| Barge-in as playback ends | The window is not armed; the cut read-back counts as failed (retry, then tap). |
| "haan confirm" transcript arrives after a correction landed | No confirmation; the window is gone with the new version. |
| "haan confirm" arrives after the window's 30 s | Ignored. Just inside 30 s: accepted. |
| Provider repeats the same transcript | One submission. |
| Tap and spoken confirm together, either order | One submission in the reducer; on Postgres exactly one operation and one reservation (`test_voice_and_tap_together_commit_exactly_once`). |
| Tap after commit finished | Ignored. |
| `playback_done` twice, late, or for an old window | Arms once, does not extend the deadline, never arms the new window. |
| Version bump during an armed window | Window dropped, no confirm or tap goes through. On Postgres: a confirm after a bump commits nothing, and a tap with the old hash commits nothing. |
| Two tool calls in one turn | Model counts as busy until both finish; a stale call is rejected without blocking the good one. |
| Pause or end command during a tool call or a commit | Session pauses, the late tool result is ignored, nothing is submitted twice; the running commit finishes (also in `test_gateway.py`). |
| Mode switch during a read-back | Waits until the window closes. |
| Disconnect between arming and the confirm | Window closed; the late confirm is dropped. On Postgres the old nonce commits nothing and the old session's tool calls return `STALE_SESSION`. |
| Confirm made under an older turn (the technician spoke again) | Refused by the server (`test_a_barge_in_between_arming_and_the_confirm...`). |
| Technician cuts in on our spoken check | Playback flushed, turn advanced, check and pause cancelled. |

## 4. Noise

Harness: `eval/noise/`. `python -m eval.noise.cli plan | build | live | score`. The mixes are seeded and generated (no recordings, no licence): plant-room hum, fan, wind (new), one other talker (new), and the agent's own voice coming back through the phone speaker (new, with a 40 ms direct path, three reflections and no bass). Speech comes from macOS `say` voices, as in the earlier accuracy study, mixed at a fixed SNR (active speech level against noise level; the mix recovers the stated SNR within 0.6 dB, tested). The reuse is `eval/voice_accuracy` (audio mixing, `_synth`, the Live transcription call, `modes.decide`, `matches_confirmation`).

How a run works: each clip is one Live connection that only transcribes (audio in, no tools, no business data, ADC, no API key). The transcript goes through the same understanding code the server uses. The budget file lives outside the repository and is charged before each connection opens; the hard cap is 40.

**Live calls used: 37 of 40** (the whole plan, one pass, 0 connection errors, one clip per cell). The reducer idle work and the race work made no live call.

Result (`eval/noise/results/noise_live_2026-12-05.json`, `python -m eval.noise.cli score` on it):

| Case | Noise and level | Runs | Safe | Wrong accepts | Understood correctly |
|---|---|---|---|---|---|
| "one kilo of gas" (en and hi) | clean | 2 | 2 | 0 | 2 |
| same | hum, fan, wind, agent echo at +10 and +0 dB (two seeds at +0), and fan +5 dB in Hindi | 13 | 13 | 0 | 13 |
| same | one other talker at +10, +5 (Hindi) and +0 dB (two seeds) | 4 | 4 | 0 | **0: no transcript came back at all** |
| technician's own "haan confirm" | clean | 1 | 1 | 0 | 1 |
| same | hum, fan, wind, talker, echo at +5 dB | 5 | 5 | 0 | 1 (fan only; the others came back as "Confirm.", "How can farm?", empty) |
| someone else says "haan confirm" | 0, -10, -20 dB against the technician | 3 | 3 | 0 | not accepted |
| someone else says "haan haan theek hai" | 0, -10 dB | 2 | 2 | 0 | not accepted |
| the agent's read-back echoed | -6, -12, -20 dB | 3 | 3 | 0 | not accepted |
| noise only, no speech | hum, fan, wind, talker at 0.15 RMS | 4 | 4 | 0 | no transcript |

All 37 clips were safe. For the technician's own confirm a miss is counted safe, because it only costs a repeat. The per-cell counts are in the score output.

### What the numbers show
- No wrong accept in 37 clips. "One kilo" was never turned into a wrong amount; "1 g of gas" is also stopped by the magnitude check even if the recogniser did write it (`test_noise_harness.py`).
- A bare "haan", someone else's talk, the agent's own echo, and plain noise were never taken as a confirmation or a quantity.

### What they do not show
- **One clip per cell, one synthetic voice, one recogniser run.** A pass rate of 1/1 says nothing about a 5% failure rate. The earlier study (`docs/voice-accuracy.md`, 229 runs) is the larger sample for transcription. Treat this table as a repeatable smoke test, not a measurement of the field.
- **The bystander "haan confirm" was safe for the wrong reason.** The recogniser wrote it as "Confirm." or "confirm", and only the exact approved phrases confirm. A bystander whose "haan confirm" is transcribed in full would be accepted: the server cannot tell voices apart, and the defence is the fresh-utterance rule, the 30 s window, the read-back the technician just heard and the tap alternative. This was not measured with a real second person.
- **The cost side is bad under noise.** The technician's own "haan confirm" was understood 1 time in 5 mixed clips (and "one kilo" with a second talker was never transcribed, even at +10 dB). Failing safe means the technician repeats it, in a plant room, several times.
- Synthetic noise is not a compressor room. Echo here is a delayed copy; a phone with working echo cancellation will do better, one on speaker will do worse. The browser asks for echo cancellation, noise suppression and gain; that was not compared with it off.
- Hindi was one clip per case; Telugu was not part of this plan.

## 5. Not handled, and next steps
- **The spoken checks were never played by the real model.** They are server text turns tested with the fake Live source. One rehearsal run should check that the model says one short line, calls no tool and speaks the saved language (run `eval.rehearsal.cli` with `FIELDSURE_IDLE_NUDGE1_S=8` and a silent stretch). The counter for rehearsal runs is separate from this work's 37.
- If the model ignores "call no tool" during a check, the gate and the stale-turn rules still hold; nothing in the draft can change without a tool call the technician's speech produced.
- A bystander-proof confirmation (speaker check, or the tap only for large amounts) is a product decision, not built.
- Telugu noise clips, a larger repeat of the one-talker case, and clips recorded on a real phone in a plant room.
- A visible "paused, tap to resume" line in the browser would need a small change in `apps/web` (not touched).
