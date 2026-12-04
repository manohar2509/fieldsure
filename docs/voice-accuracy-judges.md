# Voice accuracy in noise: one page for the judges

All speech is synthetic (macOS voices: Hindi, Telugu, Indian English), all noise is generated and seeded, no real technicians, no real plant room. Full method, counts and limits: [voice-accuracy.md](voice-accuracy.md). Numbers are from real Gemini Live runs (`gemini-3.8-live`, `asia-south1`, no API key) and offline tests. Anything not measured is marked.

## The claim we make

FieldSure does not promise a perfect recogniser. It promises that **a wrong number does not reach the stock or the bill without the technician hearing it and saying "haan confirm", and noise makes the agent ask again instead of guessing.**

## Noise numbers (229 live runs, 13 phrases, 4 noise kinds)

| Speech to noise | Correct | Asked again | Wrong value accepted by the text layer | Nothing heard |
|---|---|---|---|---|
| Clean | 10 of 13 | 2 | 1 | 0 |
| 20 dB | 42 of 52 | 9 | 1 | 0 |
| 10 dB | 37 of 52 | 13 | 2 | 0 |
| 5 dB | 34 of 52 | 12 | 3 | 3 |
| 0 dB | 26 of 52 | 11 | 3 | 12 (all crowd babble) |

- Compressor hum, fan and clatter change little, even at 0 dB. Other people talking is the hard case: at 0 dB the recogniser returned nothing in 12 of 13 runs. That is a safe failure, and it is why push to talk exists.
- 8 clips of noise with no speech: 8 empty transcripts. Noise alone never became a number or a "yes".
- Of the 10 wrong values, 8 are one phrase ("ढाई किलो", two and a half kilos, written as "2 किलो", also in clean audio). That is the recogniser, not the noise. The read-back says "2 kg", the technician who said 2.5 does not confirm.

## False positives: before and after (offline, 69 quantity cases)

Wrong values accepted by the understanding layer: **21 before, 2 after.** Fixed: "two point five" read as 5, "teen ya char kilo" read as 4, "kuch kilo gas daal do" read as 2, "VRF 100 5 gram" read as 105 g, "Sava do kilo" read as 2 kg, "1 g gas" for "1 kg" (the last one only once the magnitude check is wired). Still wrong, and shown: "four kilo" heard for "two" and "six" for "five", which no text rule can know. Also fixed: the Hindi "haan confirm" with the spelling Live really uses was refused in 8 of 15 runs. Part names: 0 wrong in 15 cases (9 asked, all should be). Confirmation phrases: 0 wrong accepts in 20.

The cases were written after the bugs were found, so "before" is bad by construction. The value is that each fix has a test and the controls still pass.

## The layers that protect a wrong number

1. Browser microphone processing (echo cancellation, noise suppression, gain). Built. Effect not measured.
2. Push to talk. Built. Best defence against other people talking.
3. Recogniser settings. Defaults. Nothing we tried helped in general.
4. Number normaliser: refuses what it cannot read (two quantities, "or", ids next to numbers, unknown units).
5. Catalogue range rule on the server.
6. Magnitude check ("1 gram or 1 kilo?", "25 or 2.5?"). Written and tested, not wired yet.
7. The model's number is compared with what the technician said.
8. Server-written read-back, spoken only after playback ends.
9. One fresh "haan confirm" within 30 seconds, or a tap. A bare "haan" is refused.
10. Manager approval above the spending cap.

## What is still a limit

- A valid but wrong number ("four" for "two") cannot be caught by text. Layers 8 and 9 catch it if the technician listens.
- Someone else saying "haan confirm" cannot be told from the technician by text.
- Crowd babble at 0 dB defeats the recogniser.
- Not measured: the browser's own noise suppression on or off, the agent hearing its own voice, real accents, a real plant room, a telephone line (we have none, so the 8 kHz anti-alias point does not apply to us).

## Recommended Live changes

Keep transcription verbatim. Do not add a vocabulary of number words (it looked like a win on its own test phrases and was worse on held-out ones). Pass the technician's language as `language_codes`: the best result we found, on 102 runs Hindi and Telugu correct went from 68 to 86 and wrong values from 9 to 2 (one synthetic speaker per language, code-mixed speech not yet tested). Leave start and end sensitivity alone until real recordings show a problem. Default to push to talk when the noise floor is high. These are proposals for the owner, in change request 23.
