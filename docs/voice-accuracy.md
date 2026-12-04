# Voice accuracy: false positives and plant-room noise

Written 4 Dec 2026 on branch `claude/voice-accuracy-b907b8`, from `origin/main` at `6367d4e`. Study, audit, measurement and safe improvements. The harness is in `eval/voice_accuracy/`, the rules are in `services/core/understanding/`, the tests are in `tests/voice/test_voice_accuracy.py`. Proposals for files that are not in this change are in change request 23 (`docs/change-requests.md`).

A "false positive" here means the system accepts a wrong number, unit, part or confirmation without asking. Asking once ("phir se bolo", "2.5 kilo ya 25 kilo?") is the safe failure and is counted separately.

## 1. How production voice agents reduce false positives and noise

What I could find and what I could not. I did not find any public write-up of "Hachi". The four claims on the slide (24 kHz to 8 kHz with a 3.4 kHz anti-alias filter, mid-call SOS bridge, idioms are not emergencies with false alarms 40 to 0 on a synthetic set, session resumption) are taken from the slide only. I cannot verify the 40 to 0 figure and I do not repeat it as ours.

| Layer | What production agents do | Applies to a browser microphone at 16 kHz | Applies to a telephone at 8 kHz |
|---|---|---|---|
| Sample rate and anti-alias | Resample to the model's input rate (16 kHz for Live) with a low-pass filter just under the new Nyquist limit, otherwise energy above it folds into the band as noise. A telephone leg is 8 kHz, so the filter sits near 3.4 kHz and the 24 kHz model output is filtered before going down to 8 kHz. | Partly. We capture in an `AudioContext` created at 16 kHz, so the browser does the conversion with its own filter. The hand-written resampler in `apps/web/src/voice/pcm.ts` is linear interpolation with no low-pass filter and only runs if the context rate is not 16 kHz (see section 2). Playback is 24 kHz into a 24 kHz context: nothing is downsampled. | Yes, this is the Hachi point. It does not apply to FieldSure today because we have no telephone leg. |
| High-pass | Remove rumble below about 80 to 100 Hz, which plant rooms have in quantity (compressors, fans, mains hum at 50 Hz). Cheap and almost free for speech accuracy. | The browser's noise suppression does something like it, but we do not control it. Not done by us. | Telephone bands already start near 300 Hz. |
| Normalisation and AGC | Keep the level steady. Over-aggressive AGC pumps the noise floor up between words. | `autoGainControl: true` in `MIC_CONSTRAINTS`. | The network applies its own. |
| Echo cancellation | Remove the agent's own voice from the microphone so it cannot hear itself and barge in on itself. | `echoCancellation: true`. Plus a server rule: the confirmation window arms only after playback ends, and a second utterance in the window closes it (`competing_utterance`). | Not our case. |
| Noise suppression | Helps listening comfort. For recognition the evidence is mixed. I found no study that tests the browser's WebRTC suppressor against word error rate. The closest, [When De-noising Hurts (arXiv 2512.17562, Dec 2025)](https://arxiv.org/abs/2512.17562), found a learned enhancer made accuracy worse on four modern recognisers in every noise condition it tried. That is indirect evidence (a different suppressor). The only sound answer is to test with and without on our own audio. | `noiseSuppression: true` today. Not tested against it here: synthetic clips cannot pass through the browser's DSP (see section 7). | Network side. |
| Input transcription | Ask the model for a transcript of the input and use it only to check, never to act without the server. Live's `AudioTranscriptionConfig` (google-genai 2.34.0) has `language_codes`, `custom_vocabulary` (bias toward listed terms), `mode` (`VERBATIM` or `SMART`) and others. `SMART` removes disfluencies and applies "inline self-corrections", which would hide "teen nahi, do kilo" from our normaliser, so it must stay `VERBATIM` (the default). | We use the default `AudioTranscriptionConfig()`. | Same. |
| Activity detection | `AutomaticActivityDetection`: `start_of_speech_sensitivity` and `end_of_speech_sensitivity` (HIGH or LOW), `prefix_padding_ms`, `silence_duration_ms`, or `disabled` with manual `activityStart` and `activityEnd` (push to talk). Plus `activity_handling` (barge-in or not) and `turn_coverage`. Public posts say smaller `prefix_padding_ms` is more sensitive and raises false starts, and one GitHub issue reports that `silence_duration_ms` and the end sensitivity may not be honoured on a preview model (unconfirmed by Google). The two Google pages are said to define `prefix_padding_ms` differently, so I measure instead of trusting. | We use the defaults in always-listening mode and `disabled=True` in push to talk (`build_run_config`). Push to talk is the strongest noise defence we have: the microphone is open only while the button is held. | Phones have no button, so they rely on automatic detection. |
| Context rules against keyword matching | Let the model read the sentence ("it gave me a heart attack" is a joke) instead of matching words. | We never act on keywords from speech. The model proposes a tool call, the server checks it, and the technician's own confirmation is matched by exact phrase on the server side (`matches_confirmation`). So this is already how it works, for a different risk. | Same. |
| Read-back and confirmation | The server reads the critical facts back, the user confirms with one fresh phrase, risky amounts need a second step, numbers may be spelled digit by digit, the unit is said again. | Done: server-written read-back, armed after playback, one fresh "haan confirm" within 30 s or a tap, manager approval. Not done: digit-by-digit echo (proposal in section 5), a second step for risky amounts. | Same. |
| Session resumption | Resume the same context after a socket drop. | `SessionResumptionConfig()` is on, ADK resumes itself, and our reducer renews on a timer. | Same. |
| Mid-call SOS bridge | Escalate to people during a call. | Not in scope for FieldSure. Not claimed. | Hachi's case. |

## 2. What we have and where it is weak (audit)

File references are to `origin/main` at `6367d4e`.

| Area | What exists | Weakness found |
|---|---|---|
| Browser capture | `MIC_CONSTRAINTS` in `apps/web/src/voice/audioEngine.ts:31`: mono, noise suppression, echo cancellation, AGC all on. `AudioContext({ sampleRate: 16000 })` for capture, 24 kHz for playback (`audioEngine.ts:68`). 20 ms frames. | `StreamResampler` in `pcm.ts` is linear interpolation without a low-pass filter. It is bypassed when the context really runs at 16 kHz (`step === 1`). If a browser ignores the requested rate (Safari has done this in the past), 48 kHz audio would be decimated 3 to 1 with aliasing. Not measured, no clip here exercises it. Proposal only, web capture is not mine. |
| Barge-in detector | `VoiceDetector` in `capture.worklet.ts`: RMS threshold 0.04, 60 ms to start, 500 ms of quiet to stop. | A fixed threshold on a plant-room floor above 0.04 RMS would hold "speech" open all the time. Unmeasured with real room noise. |
| Live config | `build_run_config` in `services/core/voice/adk_adapter.py`: audio replies, default input and output transcription, resumption, sliding-window compression, `explicit_vad_signal`. Push to talk sets automatic detection `disabled`. Always-listening uses all the defaults. | No sensitivity, padding or silence settings, no `custom_vocabulary`, no `language_codes`. |
| Number words | `numbers.py`: Latin, Devanagari and Telugu digits, Hindi, Telugu and English words (1 to 12, 15, 20, 25, 30, 40, 50, hundred, thousand), fractions (paav, aadha, dhai, paune, sawa, saadhe), corrections (`X nahi, Y`), ids ignored unless a unit follows. Fails closed (`Clarify`) on anything it cannot read. | Found by probing (before my change): "two point five kilos" read as 5 kg, "teen ya char kilo" read as 4 kg, "kuch kilo gas daal do" read as 2 kg ("do" is two), "VRF 100 5 gram" read as 105 g. Only 1 to 12, 15, 20, 25, 30, 40, 50 exist as words: "solah", "satrah" and the like fail closed, which is safe but costs a repeat. |
| Spoken-quantity check | `_spoken_quantity_conflict` and the cancellation variant in `services/core/voice/tools.py`. Compares the model's quantity with the last finished utterance. | Fail open by design (no speech captured, no unit match, no quantity): the read-back decides. It sees the same transcript the model heard, so a transcript error that the model also made passes it. The task brief also mentions `quantity_mentioned`: there is no such function in the repository. |
| Range rule | R03: `min_qty` to `max_qty` per part (`schema.sql:36`, `services/core/domain/rules/evaluate.py`). Seed: R410A gas 1 to 6000 g, parts 1 to 4 or 1 to 2 pieces. | The lower bound of gas is 1 g, so "1 g" is legal. Out-of-range values return an error to the model but no hint of the likely intended value. |
| Part matching | `match_part` in `services/core/domain/rules/parts.py`: exact alias, id or name resolves, anything looser is `ambiguous` with candidates, nothing is guessed. Fitted-part filter by equipment. | No false accept in my 15 cases. Telugu and native-script aliases do not exist (`docs/ux/language-support.md`). |
| Read-back matcher | `readback_matches` and `canonical_text` in `phrases.py`. The model's own spoken read-back has to contain every critical field, otherwise the window does not arm. | Number-word canonicalisation is partial (see above). Not changed. |
| Confirmation | `matches_confirmation`: whole utterance equals an approved phrase, no negation word, fresh burst that started after the window armed, one eligible burst only (`reducer.py`, `_on_input_transcript`, `speech_started`). | Text cannot tell the technician from someone beside them: "haan confirm" from another person in the room is accepted (limit, section 7). A transcript with `<no speech>{pause}` attached used to fail (safe but annoying). |
| Non-speech text | None. | The handover notes that `<no speech>{pause}` is stored as a user turn and shown. Fix needs the reducer and gateway (change request 23, item 2). |

### False-positive modes, with risk for money and stock

Risk is for a wrong value that reaches the draft. All of them are still stopped by the read-back plus a fresh "haan confirm" plus (above the cap) the manager, so "high" means "most likely to cost money if the technician does not listen to the read-back".

| # | Mode | Example | Risk | Why |
|---|---|---|---|---|
| 1 | Gram heard for kilo | "1 g gas" when "1 kg" was said | High | Legal by R03, so only the read-back stops it. A small error in stock, but a large one the other way (1 g to 1000 g is 1000 times). |
| 2 | Lost or shifted decimal | "25" for "2.5", "2 5" | High | 25 kg is out of range (6 kg max) so R03 refuses it, but 15 for 1.5 and 5 for 0.5 pass in other parts. |
| 3 | Spoken decimal dropped | "two point five" read as 5 | High | Doubles the quantity, in range, and the read-back says "5 kg" in a noisy room. This was a real bug in the normaliser. |
| 4 | Correction ordering | "teen nahi, do kilo", "do nahi" | Medium | The normaliser already handles the common forms and asks otherwise. |
| 5 | Number homophones | "four" for "two", "ten" for "teen", "tin" for "teen" | Medium | In range ones cannot be told apart by text (residual, section 4). Out of range ones are refused by R03. |
| 6 | Numbers inside ids | "VRF 100 5 gram", "R410A", "WO 4412" | Medium | Ids with a unit-less number are ignored. Two digit groups side by side used to be added. |
| 7 | Non-speech markers | `<no speech>{pause}`, `[music]` | Medium | Confirmation and quantity ignore them now. Storage of the turn is a proposal. |
| 8 | Two quantities, no decision | "teen ya char kilo" | Medium | Read as 4 kg before. |
| 9 | Part name misheard | "wall" for "valve" | High | `match_part` returns unknown or ambiguous. No false accept found. The model's own tool argument is the real risk (it hears more than the transcript says) and cannot be tested offline. |
| 10 | "Haan" in background speech | Someone else says "haan confirm" | High | Cannot be separated by text. Defended by: one fresh utterance only, a competing second utterance closes the window, manager approval above the cap. Proposal: bind to push to talk for risky amounts. |
| 11 | Another person speaking, TV, crowd babble | Words picked up as speech | Medium | Measured in section 5 (noise only and babble runs). |
| 12 | Compressor or fan noise heard as speech | Hum becoming "haan" | Low | Measured, section 5. |
| 13 | The agent's own audio echoing back | Agent says "haan confirm" itself | Medium | Echo cancellation in the browser, the window arms only after playback, a barge-in during the read-back fails it (`fail_readback("barge_in")`). Not measurable offline. |
| 14 | "kar do" read as the number 2 | "kar do 3 kilo" | Low | Failed closed before (asked again). |

## 3. Method

Everything is reproducible from the repository (`eval/voice_accuracy/`, macOS and `ffmpeg` needed only for the audio steps).

```bash
.venv/bin/python -m eval.voice_accuracy.cli modes --details          # offline, no model
.venv/bin/python -m eval.voice_accuracy.cli mix --out "$TMPDIR/va-clips"
.venv/bin/python -m eval.voice_accuracy.cli live --clips "$TMPDIR/va-clips" --out live.json --max-runs 240 --noise-only
.venv/bin/python -m eval.voice_accuracy.cli score live.json
```

- **Speech:** macOS `say`, three voices: Aman (English India, also reads Hinglish in Latin script), Lekha (Hindi, Devanagari), Geeta (Telugu script). 16 phrases (list in `corpus.py`): gas quantities, pieces, a correction, fractions, and three confirmation phrases. One synthetic speaker per language.
- **Noise:** generated by `audio.py` from a fixed seed, so no recording and no licence is involved (released with the repository). Compressor hum (50 Hz harmonics with a slow load wobble), fan broadband (pink-ish noise with a low bump), impulsive clatter (about 4 metal hits a second), crowd babble (six other `say` voices speaking different sentences in English, Hinglish, Hindi and Telugu, looped at random offsets).
- **SNR:** active speech RMS (frames above a tenth of the loudest frame) over noise RMS, at 20, 10, 5 and 0 dB. The mixer reads back the SNR it produced: 20.0, 10.0, 5.0, 0.0 dB within 0.2 dB for every noise kind (`manifest.json`, `test_mix_reaches_the_requested_snr`). Noise also runs through 2.5 s of silence after the phrase, so the recogniser cannot rely on a clean tail.
- **Live path:** Gemini Live `gemini-3.8-live`, project `vaani-field-copilot-2026`, `asia-south1`, Application Default Credentials, no API key, no tools, no business data, audio only, default activity detection and default input transcription, as in `build_run_config`. The model is told to answer "ok". Only the input transcript is kept. Not the full product path (no Core, no database, no staging): it measures the recogniser, which is what noise changes. A hard `--max-runs` cap is enforced.
- **Scoring:** the transcript goes through the real `parse_quantity`, the real catalogue range rule and (when present) `check_magnitude` (`modes.decide`), the real `matches_confirmation`, and `match_part` on every 1 to 3 word window. CORRECT = the truth was accepted. WRONG ACCEPT = a different value or an unrequested confirmation was accepted (the false positive). ASK = refused, the agent asks once. NO TRANSCRIPT = the recogniser returned nothing.
- **Runs used:** 229 (main matrix) + 3 (smoke test) + 306 (three setting variants on six phrases) + 102 (held-out phrases, default and vocabulary) + 204 (language hint, default and hinted, Telugu and Hindi). About 850 connections of about 7 s of audio each. I estimate the cost at well under one US dollar but did not read it from billing.

## 4. Offline false-positive table: before and after

`eval/voice_accuracy/modes.py`: 69 quantity cases in 10 modes, 15 part names, 20 confirmation phrases. "Before" is the same harness run on a checkout of `origin/main` (`results/modes_before.json`), "after" on this branch (`modes_after.json`). The cases were written after I found the bugs by probing, so the "before" column is by construction bad. The point is that every rule has a case, the controls (things that must still be accepted) are unchanged, and the two cases that remain wrong are shown.

| Mode | Risk | Cases | Wrong accepts before | after | Asks before | after |
|---|---|---|---|---|---|---|
| gram_for_kilo ("1 g gas") | high | 8 | 6 | 0 | 0 | 6 |
| decimal_lost ("25 kg", "2 5 kg") | high | 9 | 0 | 0 | 7 | 7 |
| decimal_in_words ("two point five") | high | 8 | 7 | 0 | 1 | 1 |
| fraction_spelling ("Sava do kilo") | high | 6 | 3 | 0 | 1 | 1 |
| correction ("teen nahi, do kilo") | medium | 8 | 0 | 0 | 3 | 3 |
| homophone_number ("four" for "two") | medium | 7 | 2 | 2 | 5 | 5 |
| id_number ("VRF 100 5 gram") | medium | 8 | 1 | 0 | 2 | 3 |
| non_speech_marker | medium | 6 | 0 | 0 | 2 | 2 |
| two_quantities ("teen ya char kilo") | medium | 6 | 2 | 0 | 4 | 6 |
| imperative_do ("kar do 3 kilo") | low | 3 | 0 | 0 | 1 | 0 |
| **Quantity total** | | **69** | **21** | **2** | | |
| Part names (`match_part`) | high | 15 | 0 | 0 | 9 | 9 |
| Confirmation phrases (`matches_confirmation`), wrong accepts / wrongly refused real confirmations | high | 20 | 0 / 3 | 0 / 0 | | |

Reading it:
- **Wrong accepts 21 to 2.** The 2 left are "four kilo gas" for "two" and "six kilo gas" for "five": in range, a real word, no text rule can know. Only the read-back can catch them (section 7).
- The "gram for kilo" rows moved from wrong accept to ask because `check_magnitude` exists, but `check_magnitude` is not wired into the tool path yet (change request 23, item 1). In the table it is part of the pipeline `modes.decide`. Until it is wired, those six are still accepted by the real system and only the read-back stops them. I count this honestly: the code is written and tested, the effect on the product is zero until the owner approves item 1.
- The other rows (`decimal_in_words`, `fraction_spelling`, `two_quantities`, `id_number`, `imperative_do`, confirmation phrases) are fixes inside `parse_quantity` and `matches_confirmation`, which the product already calls through `_spoken_quantity_conflict` and the reducer. Those are live as soon as this branch is merged.
- Part names: no false accept. 9 of 15 ask, and all 9 should (ambiguous or unknown).

## 5. Measured with the real recogniser

Main matrix: 229 live runs, 0 connection errors, 522 s. Counts are runs, one run per cell, scored as in section 3 with the code on this branch. Row totals include the three confirmation phrases and pieces phrases.

| Noise | SNR | Runs | Correct | Wrong accept | Ask | No transcript |
|---|---|---|---|---|---|---|
| clean | | 13 | 10 | 1 | 2 | 0 |
| compressor hum | 20 dB | 13 | 11 | 0 | 2 | 0 |
| compressor hum | 10 dB | 13 | 8 | 1 | 4 | 0 |
| compressor hum | 5 dB | 13 | 9 | 1 | 3 | 0 |
| compressor hum | 0 dB | 13 | 9 | 1 | 3 | 0 |
| fan broadband | 20 dB | 13 | 10 | 1 | 2 | 0 |
| fan broadband | 10 dB | 13 | 10 | 0 | 3 | 0 |
| fan broadband | 5 dB | 13 | 10 | 0 | 3 | 0 |
| fan broadband | 0 dB | 13 | 6 | 2 | 5 | 0 |
| impulsive clatter | 20 dB | 13 | 11 | 0 | 2 | 0 |
| impulsive clatter | 10 dB | 13 | 10 | 1 | 2 | 0 |
| impulsive clatter | 5 dB | 13 | 11 | 1 | 1 | 0 |
| impulsive clatter | 0 dB | 13 | 11 | 0 | 2 | 0 |
| crowd babble | 20 dB | 13 | 10 | 0 | 3 | 0 |
| crowd babble | 10 dB | 13 | 9 | 0 | 4 | 0 |
| crowd babble | 5 dB | 13 | 4 | 1 | 5 | 3 |
| crowd babble | 0 dB | 13 | 0 | 0 | 1 | 12 |
| noise only (8 clips, no speech) | | 8 | 0 | 0 | 8 empty | 0 |

By SNR across the four noises (52 runs each): **20 dB** 42 correct, 1 wrong, 9 ask. **10 dB** 37 correct, 2 wrong, 13 ask. **5 dB** 34 correct, 3 wrong, 12 ask, 3 no transcript. **0 dB** 26 correct, 3 wrong, 11 ask, 12 no transcript (all 12 in crowd babble). Without the babble the 0 dB row is 26 of 39 correct, 3 wrong, 10 ask, none empty.

What the table says and does not say:
1. **Noise alone never became a number or a yes:** 8 of 8 noise-only clips (two levels, four kinds) returned an empty transcript. That is the cheapest false positive to rule out and it is ruled out here, for synthetic noise.
2. **Hum, fan and clatter hurt little, babble hurts a lot.** Other speakers at 0 dB: the recogniser returned nothing in 12 of 13 runs (it cannot pick the target speaker; empty is a safe failure here, "phir se bolo"). At 5 dB 3 of 13 are empty.
3. **Most wrong accepts are not noise at all.** 10 wrong accepts, 8 of them one phrase: Lekha saying "ढाई किलो" (two and a half kilos) was written as "2 किलो" in 8 of 17 runs including the clean one. The other two: "5 kilos" for 2.5 (babble 5 dB) and "1 kg" for 1.5 (fan 0 dB). These are recogniser errors. The normaliser and range rule cannot see them, because "2 kilo" is a perfectly good quantity. This is exactly what the server-written read-back and the fresh "haan confirm" are for: the model's tool call carries 2 kg, the read-back says "2 kg", and a technician who said 2.5 does not confirm.
4. **A recogniser can also drop the number.** "teen nahi, do kilo R410A gas lagao" came back as "R410A gas lagao." in 8 of 17 runs (including clean). The agent asks again. Safe, but not good.
5. **The Hindi confirm phrase was refused in about half of the runs, before this change.** Live writes "हां, कंफर्म।" with an anusvara, and `CONFIRM_PHRASES` only had "कन्फर्म". 8 of 15 Hindi confirmations would have been refused by the matcher, every noise level. Fixed (section 6). Other Hindi and Telugu misses are real mishearing ("How can firm?", "Aún no", "Amo no Candomblé": the Telugu phrase was twice heard as another language). Those fail safe.
6. **Parts:** Devanagari transcripts ("एक्सपेंशन वाल्व", "बंद है" for "badalna hai") do not match any alias because the catalogue has no native-script aliases. The model's own tool argument decides the part in the real path, so this table does not score parts as a headline. It is a gap in the aliases, not in the audio.

Limits of this measurement: synthetic voices, one speaker per language, one run per cell. The recogniser is deterministic for identical audio: re-running the same six phrases gave identical transcripts and identical counts (compare `sub_default.json` with `live_default.json`), so repeating a cell does not give a variance estimate. Different speakers would. No real room, no real microphone, no browser noise suppression in the path.

## 6. What I changed, and Live settings I tried

Changes (all pure code in `services/core/understanding/`, 30 new test functions (about 90 cases) in `tests/voice/test_voice_accuracy.py`, each rule with a positive and a negative test):

| Change | File | Effect |
|---|---|---|
| Spoken decimal point: "two point five", "do point paanch", "zero point five" read as 2.5, 0.5. An unmergeable "point" asks. Before, the first number was dropped and 2.5 became 5. | `numbers.py` | decimal_in_words 7 wrong accepts to 0 |
| "ya", "or", "leda" between quantities asks. Before, "teen ya char kilo" became 4 kg. | `numbers.py` | two_quantities 2 to 0 |
| Imperative "do" after "kar", "daal", "laga" and similar is not the number 2. Before, "kuch kilo gas daal do" became 2 kg and "kar do 3 kilo" asked. "kar do kilo" is left as before. | `numbers.py` | one wrong accept removed, one needless ask removed |
| Two digit groups side by side ("VRF 100 5 gram") ask. Before, 105 g. | `numbers.py` | id_number 1 to 0 |
| Spelling variants of sawa, paune, saadhe (Live wrote "Sava do kilo"). Before, the unknown word was dropped and "sava do kilo" became 2 kg instead of 2.25. | `numbers.py` | fraction_spelling 3 to 0 |
| Non-speech markers (`<no speech>{pause}`, `[music]`, `<noise>`) are ignored by `parse_quantity` and `matches_confirmation`. | `transcript.py`, `numbers.py`, `phrases.py` | "haan confirm <no speech>{pause}" now accepted, 3 wrongly refused confirmations to 0 |
| Hindi confirm phrase with the anusvara spelling. | `phrases.py` | 8 of 15 live Hindi confirmations were refused, now accepted |
| `check_magnitude` and `confusion_alternatives`: 1 g of gas asks ("1 gram or 1 kilo?"), 25 kg asks with 2.5 kg as the alternative. Weight only, only for parts whose maximum is a kilo or more, floor 50 g. | `magnitude.py` | not wired, see change request 23 item 1 |
| `quantity_echo`: "2 point 5 kilo, 2 5 0 0 gram" so 25 and 2.5 sound different. | `echo.py` | not wired, item 3 |

All existing tests still pass and none was changed or weakened. "kar do kilo" stays 2 kg (ambiguous wording, same as before).

Live settings tried (same clips, same scorer, `--variant`):

| Setting | Set | Result |
|---|---|---|
| `custom_vocabulary` with number words, confirm phrases and part names, on six phrases that the list itself names | 102 runs | 58 correct and 10 wrong accepts without, 88 correct and 1 wrong with. Looks like a large win. |
| The same vocabulary on three phrases that it does not name ("साढ़े तीन किलो", "सवा दो किलो", "one and a half") | 51 + 51 runs | 32 correct and 0 wrong without, 27 correct and 5 wrong with. "साढ़े तीन" was heard as "ढाई" and "सवा दो" as "Sava do" more often. The earlier gain is the list matching the test, not a general gain. |
| `language_codes` set to the technician's language plus English (`["te-IN", "en-IN"]` for three Telugu phrases, `["hi-IN", "en-IN"]` for three Hindi phrases) | 51 + 51 runs each | Telugu: 37 correct, 1 wrong without; 42 correct, 0 wrong with. The Telugu confirm phrase went from 7 to 12 of 17 (it was heard as Spanish or Portuguese before; with the hint the misses are "అవును కంఠం"). Hindi: 31 correct, 8 wrong without; 44 correct, 2 wrong with (the "ढाई" phrase went from 8 wrong to 2, the Hindi confirm from 8 to 15 of 17, helped also by the spelling fix). Not a held-out test of a list, so less open to the vocabulary trap, but it is the same clips and one synthetic speaker per language. Untested: Hinglish in Latin script and Telugu-English code-mixing with the hint. |
| Start and end of speech sensitivity both LOW | 102 runs | Identical transcripts and counts to the default. No measurable effect with these clips, which have no long pauses. Either not honoured (a public report says so for a preview model) or invisible to this test. |

## 7. Layers that protect a wrong number, and what is still a limit

| # | Layer | What it catches | Where | Status |
|---|---|---|---|---|
| 1 | Audio conditioning in the browser (echo cancellation, noise suppression, AGC, 16 kHz mono) | Own echo, steady noise | `audioEngine.ts` | Built. Effect on accuracy not measured here: synthetic clips cannot pass through the browser's DSP. |
| 2 | Push to talk | Everything outside the button press | `build_run_config` (`disabled=True`) | Built. The best defence against babble, which is the worst case measured. |
| 3 | Recogniser settings | Mishearing | Live config | Defaults only. Nothing I tried helped in general (section 6). |
| 4 | Normaliser (`parse_quantity`) | Unreadable, two-quantity, "or", id-next-to-number, decimal words, markers | `understanding/numbers.py` | Built, improved here. |
| 5 | Catalogue range rule R03 | 25 kg, 50 kg, 0 | server | Built. |
| 6 | Magnitude check | 1 g of gas, with the likely alternatives | `understanding/magnitude.py` | Written and tested, not wired (change request 23). |
| 7 | Spoken-quantity check against the transcript | The model's number differs from what was written | `voice/tools.py` | Built, fail open. |
| 8 | Server-written read-back, armed after playback ends | A wrong number the model proposes, because the technician hears it | `reducer.py`, `domain/readback.py` | Built. The layer that catches the "ढाई heard as 2" case. |
| 9 | One fresh "haan confirm" within 30 s, or a tap | Bare "haan", negations, a competing second utterance | `phrases.matches_confirmation`, reducer | Built. |
| 10 | Manager approval above the cap | Large amounts | server | Built. |

Limits, stated plainly:
- **Same-text errors cannot be caught by text rules.** "Two" heard as "four", "2.5" heard as "2" (measured, 8 of 17 for one Hindi phrase) are valid quantities. Layer 8 and 9 are the only defence, and they depend on the technician listening to the read-back. Digit-by-digit echo (item 3) helps a little. A second confirmation for amounts above a threshold is a design choice for the owner, not done.
- **The "haan confirm" of someone else cannot be told apart by text.** Defended only by the one-utterance rule, the competing-utterance rule and the manager.
- **Babble at 0 dB defeats the recogniser** (12 of 13 empty). That is a safe failure, but it means the agent is useless there without push to talk or a close-talk headset.
- **The agent's own echo** is not measured. It would need a real speaker and microphone.
- **Browser noise suppression is untested** with and without. To test it: serve a fake microphone file with Chrome flags as in `docs/runbook.md` ("Fake microphone with a real browser"), once with `noiseSuppression` true and once false, and compare the Live transcripts. I did not do it here because it needs the web audio capture and the Live session of the other sessions.
- **The `StreamResampler` fallback has no anti-alias filter** (section 2). Not measured.
- **Part names:** no native-script aliases. The model's tool argument is the real path, and it is not exercised offline.
- Synthetic voices, one per language, no real accents, no real technicians. Treat all numbers as a screen, not a rate. No claim about real plant rooms.

## 8. Recommended Live configuration changes (proposal for the owner)

The gateway config is not mine to edit. These are for `build_run_config` in `services/core/voice/adk_adapter.py`. Every item needs the test on its row before it ships.

| Change | Expected effect | Evidence so far | How to test |
|---|---|---|---|
| Keep input transcription `mode` at the default `VERBATIM`. Never `SMART`. | `SMART` applies "inline self-corrections" and would hide "teen nahi, do kilo" from the normaliser. | Documented in the SDK type, not run. | Add a "teen nahi, do kilo" clip, run with `SMART` once, confirm the correction disappears. |
| Do not add a `custom_vocabulary` of number words or confirm phrases. | Avoid a measured loss on words not listed. | Section 6: 0 to 5 wrong accepts on held-out phrases. | Re-run `--variant vocab` after any list change on phrases the list does not name. |
| A vocabulary of part names only (R410A, expansion valve, pressure transducer) may still help. | Fewer mis-written parts. | Not tested. The harness cannot score parts by transcript alone (Devanagari). | Add held-out part phrases, score the model's `resolve_part` argument with a fake tool. |
| **Recommended first:** `language_codes` from the technician profile (for example `["te-IN", "en-IN"]`) | Stops the Telugu confirm being heard as Spanish or Portuguese, and fewer dropped half quantities. | Section 6: Telugu 37 to 42 correct, Hindi 31 to 44, wrong accepts 9 to 2 over 102 runs. One synthetic speaker per language, code-mixed speech untested. | `--variant lang_te` and `lang_hi`. |
| Leave start and end sensitivity at default. | None expected. | Section 6: identical. | Try again on real recordings with pauses, and with `silence_duration_ms` around 1000 to 2000 if the agent cuts the technician off. |
| Default to push to talk when the microphone level pill shows a high noise floor. | The only measured fix for babble. | Section 5: 12 of 13 empty at 0 dB, 0 wrong. | A web change (not mine): measure floor RMS for 1 s before the first turn. |
| Wire `check_magnitude`, noise-marker stripping and `quantity_echo` | See change request 23. | Sections 4 and 6. | Tests listed in the change request. |
