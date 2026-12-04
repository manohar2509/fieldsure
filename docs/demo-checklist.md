# Demo checklist (90 seconds)

Written 5 Dec 2026 from the rehearsal in `docs/runbook.md` ("Demo rehearsal on staging"). Synthetic data only. Staging is not ready until the owner has deployed the rehearsal fixes and re-seeded (open item O1 there).

## Before you start (10 minutes)
1. Owner: deploy the branch, then `make seed-staging`. This clears the stuck job WO-4429, the stale draft on WO-4412, the rehearsal jobs, and sets Ravi to Hindi (hi-en).
2. Run the rehearsal once: `.venv/bin/python -m eval.rehearsal.cli --out DIR --budget-file FILE --runs 1`. Do this only if it will not use up the voice budget; each full run is 2 live sockets. It creates its own work order and gives the stock back.
3. Four tabs, signed in with Demo people: Ravi at `/tech` on a phone or a 375 px window, Priya at `/manager`, Ops Desk at `/ops`. In Ravi's browser set `localStorage["fieldsure.firstRun.T-17"] = "1"` so the language and microphone steps are skipped, and allow the microphone once.
4. Use WO-4412. Headset or a quiet room; the agent is slower in noise and no noise claim is made.
5. Have the manager tab open on the pending list before you start talking.

## Order, what to say, fallback
| Time | Do | Say | If it fails |
|---|---|---|---|
| 0:00 | Open WO-4412 on Ravi's phone | "A repair that needs parts, an approval and an ERP entry used to be a phone call to the office." | If the agent does not greet in 5 s, press the mic button again. |
| 0:10 | Ravi: "Valve aur pressure sensor badalna hai, teen kilo gas bhi." | Nothing. | Say it again, slower, one part at a time. A draft appears in about 8 s. |
| 0:18 | While the agent talks: "Ruko, valve theek hai, sirf sensor." Then Telugu-English: "Gas rendunnara kilo." | "It stops at once." (measured 0.07 s) | If playback does not stop, tap the mic button, say it again. |
| 0:30 | If the agent asks "Validate karein?", say "Haan, check karo." | Point at the manager card: repeat repair (R06) and the cap (R08). Do not promise the agent says it aloud. | If nothing reaches the manager in 20 s, say "Haan, manager ko bhej do." |
| 0:40 | Manager (Priya): approve | "The approval is tied to this version and its hash." | If the card is missing, refresh the manager tab. |
| 0:48 | During the read-back (wait for audio), Ravi: "Ruko, gas sirf do kilo chahiye." | "The approval is now superseded." Show v-old grey. | **Most likely failure.** If the agent says nothing for 10 s, repeat the sentence once. The server now prompts the model itself, but this is not proven on staging yet. |
| 0:58 | Manager approves the new version, read-back plays, Ravi: "Haan confirm." | "One transaction, one receipt." | If the window does not arm, use the tap button on the card. |
| 1:10 | Show the receipt and the ERP row | Say "the ERP row is created through the outbox", and **do not say it synced** unless it shows SYNCED. | On staging today it stays PENDING (worker delivery is off). |
| 1:15 | Ops: press the four stress buttons | "Each button runs the attack on a copy of the data: stale approval, duplicate retry, last unit race, a fake approval claim. All four are refused." Then re-tap confirm on the receipt screen to show the same receipt returns. | Do not press them while a commit is running. |
| 1:25 | Ravi: "Client ne gas mana kar diya, gas cancel karo." then "Haan confirm." | "Reservation released, manager gets a note." | If the agent asks how much, say "Poora cancel karo." If it keeps saying "confirm" but nothing arms, stop the beat and show the cancelled-lines receipt from an earlier run. |
| 1:30 | Close | "Voice in, receipt out, even when instructions change." | |

Spare: Telugu-English works for the quantity beat every time (12 of 12 runs). Reconnect is a good extra beat: close the tab mid-draft, reopen, ask "mere draft mein kya hai?" (12 of 12 reconnects were correct).

## What not to claim
- First audio under 1 second. Measured median is 1.8 s from end of speech.
- Anything about plant-room noise (not measured on this path).
- Cost per workflow (not measured).
- Live ERP sync or a record in ERPNext (staging uses the fake ERP and the worker does not deliver).
- That the stress buttons act on the live job. They act on a copy.
- That the agent always explains why a manager is needed. Show the card.

## Reset between full runs
One full run reserves the only depot sensor and 2 kg of gas, and the voice cancel gives them back. If a run stops after the commit, say "sensor bhi cancel karo" and "gas cancel karo", or ask the owner to run `make seed-staging`. Nobody else may run `make seed-staging`, deploy or promote.
