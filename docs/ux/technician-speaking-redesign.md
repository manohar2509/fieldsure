# Technician speaking screen: review and design (6 Dec 2026)

Status: design only. Nothing is built. Mockup: `docs/ux/mockups/technician-speaking-v4.html` (open it in a browser). Same method as the other screens: review, design, owner decides, then build and test.

Device rule: phone first, 320 to 430 px wide, one hand, often in a noisy place. Type, colour and shape follow `docs/ux/consistency.md`.

## What I saw (job screen at 390 px, real page and code)

| # | Finding | Where |
|---|---|---|
| 1 | Three blocks stack before any content: the app header (64 px), a second header row with the client, job and four step labels, then a 56 px state band. The order starts about 360 px down an 844 px screen. | `Tech.tsx`, `StageSteps.tsx`, `LiveBand.tsx` |
| 2 | The same fact appears three times: the "Order" step is lit, a line says "Drafting, version 1", and the heading says "Writing it down". | `StatusLine.tsx`, `Tech.tsx` |
| 3 | The state band is a big light block (20 px text) under a dark header. It is the loudest thing on the screen, louder than the order. The reply time is a separate chip beside it and wraps on a narrow phone. | `LiveBand.tsx`, `tech.css` |
| 4 | Notices stack without a limit. Offline, live updates off, reconnecting, completed, a refusal, a stopped card, a manager "no", a version warning and an error can all sit above the order at once. | `Tech.tsx` |
| 5 | The conversation is a closed fold at the very bottom of the scroll. Its title "Recent conversation (6)" is English only, even for a Hindi or Telugu user. It has no times. The last six bubbles show a small "You" or "Vira" label inside each bubble, so the label and the text share one box. | `Tech.tsx` lines 555 to 566, `tech.css` |
| 6 | That fold sits at the end of the scroll area while the button bar is fixed over the bottom, so the last bubble slides under the bar. This is the overlap you saw. | `tech.css` |
| 7 | The "I heard" line repeats the last thing you said, which is also the newest bubble in the conversation. | `HeardLine` |
| 8 | There is almost no time anywhere on the screen. The manager wait has a stopwatch. Nothing says when the request was sent, when the manager answered, or when something was said. | whole screen |
| 9 | The four steps have long labels that wrap in Hindi and Telugu ("చదివి వినిపించడం" took two lines, now shortened). Four labels also compete with the state word for attention. | `StageSteps.tsx` |
| 10 | The state colours are a set of light tinted blocks (muted, accent, warn, speak, go, stop). On the dark header they are a second colour system. | `LiveState.tsx` `TONE` |

What works and stays: the live state names and icons (each state has its own icon and word, so colour is never the only signal), the real microphone level driving the listening ring, the stopwatch for the manager wait, the confirm ring, the stage logic in `core/techStage.ts`, indigo as the action colour.

## What the technician needs, in order

1. Is it listening to me right now? (state)
2. Did it hear me right? (the order and the heard words)
3. Where is this job? (progress)
4. What was said, and when? (conversation, only when asked)

The screen should answer 1 and 2 without scrolling, 3 in one glance, and 4 on request.

## Design

### The header: one dark block, three short rows (see mockup screens 2 and 3)

Target: 128 px instead of about 230 px, so the order starts at about y=250.

| Row | Content | Height |
|---|---|---|
| Who | Back, client name (one line, ellipsis), "VRF-02 · WO-4412 · v2", avatar | 56 px |
| Where | Four thin segments, and one line under them: "**Order** · step 1 of 4" on the left, "next: Manager" or "sent 10:42" on the right. Only the current step is named. | 28 px |
| What the mic is doing | The live state strip, see below | 44 px |

- The progress segments keep today's colours: done in the lighter indigo, current white, stepped back amber. "Stepped back" also says so in words ("stepped back"), so it is not colour alone.
- Version moves into the sub line ("v2"). The separate "Drafting, version 1" line goes away. It stays as a visually hidden live region so screen readers still hear it.
- The avatar stays: it opens the language and device settings, and a technician needs it.

### The state strip (one component, ten states)

One dark strip, always the same height, inside the header. Icon in a filled circle, the word at 16 px semibold, an optional clock on the right, then the conversation button.

| State | Icon | Word colour | Right side |
|---|---|---|---|
| Connecting | dots | grey | |
| Mic off | mic with a slash | grey | |
| Listening | filled dot with the level ring | light indigo | reply time of the last answer ("1.2 s") |
| Hearing you | notes | light indigo | |
| Checking | dots | amber | |
| Speaking (Vira talks) | play | teal | |
| Manager is looking | hourglass | amber | stopwatch since sent ("2:14") |
| Say "haan confirm" | tick | green | seconds left in the window |
| Reconnecting | circular arrow | amber | |
| Voice stopped | exclamation | red | |

- Colours are the existing tokens on the ink, no new hues. Every word and icon is at least 4.5 to 1 against the ink. The icon circle is filled with the lighter form of the same hue.
- The reply time stops being a separate chip. It is a small number on the right of the Listening state, so nothing wraps.
- The word may use two lines for long Hindi and Telugu wording (mockup screen 6). The strip grows by one line, nothing is cut off, and the line height is the Indic one (1.6 to 1.7).
- Same reading order on every state: icon, word, number, chat. A person learns it once.

### One notice at a time (mockup screen 4)

Today up to nine notices can stack. Rule: one notice slot above the order, shown in this priority, the rest queue behind it with a small "1 more message waiting" line.

1. Voice problem (microphone, network, gave up) with its fix steps.
2. Session stopped or paused.
3. The server refused something ("not sure I heard that", "not allowed").
4. Manager said no, with the manager's note and the time.
5. The approval was voided.
6. Connection notes (offline, live updates off, reconnecting). These move to the strip instead: the state becomes "Reconnecting" and an offline dot, so they stop being a block.

Each notice carries its time ("The manager said no · 10:51"). A notice is dismissed by the next change in the order or by its own action, never by a timer.

### The order block

- "Writing it down" shrinks to the standard small label ("ORDER", with "2 lines" on the right). The order card, the customer total and the attention card stay as built.
- "Wrong? Say it or tap" stays as a one-line muted hint under the card.

### What I heard

One line with its time ("10:42 · just now"), shown only while it is the newest thing said and nothing else needs the space. It is the live caption, not a second copy of the conversation.

### The conversation (mockup screen 5)

- A chat button with the count sits in the state strip, on every state. It opens a full-height sheet titled "Conversation" (translated, and in native script for Hindi and Telugu). Close is a labelled button, not an icon.
- Message layout: the speaker and the time move out of the bubble, onto a small line under it ("You · 10:41", "Vira · 10:41 · replied in 1.4 s"). The bubble holds only the words. Your messages sit on the right in indigo tint, Vira's on the left in white. Maximum width 84 percent, long words wrap.
- Time rules: a "Today" pill at the top, a gap pill whenever more than two minutes pass ("10:42 · sent to Priya"), and the key job events appear in the same list as pills: sent to manager, manager yes or no, read-back, saved. That makes it one story, not two lists.
- Shows the last 20 messages, newest at the bottom, scrolled to the end when it opens. Older ones are in the job details.
- Overlap fix: the sheet covers the button bar, so nothing slides under it. The sheet pads the bottom by the safe area. The in-page fold is removed.
- Time format: the phone's own clock and locale, with Latin digits so numbers read the same in every language ("10:42"). Hindi and Telugu use the 12 hour form with the native words for morning and evening only if the owner wants it (open point 2).

### Where time shows on the screen

| Place | What |
|---|---|
| Header, progress line | "sent 10:42" while the manager has it, "saved 10:55" after commit |
| State strip | stopwatch while waiting, seconds left in the confirm window, reply time while listening |
| Notices | the time the manager decided |
| Heard line | "10:42 · just now" |
| Conversation | time on every message, gap pills, event pills |

### Widths

- 320 px: the client name truncates with an ellipsis, the "next:" text on the progress line is dropped, the chat button shows only the icon and the count. Tap targets stay at 44 px.
- 430 px and tablets: same layout, wider order card.

## What stays the same, and what changes in the code

| Item | Change |
|---|---|
| `StageSteps` | Becomes the progress line: segments plus one label. Same stage logic. |
| `LiveBand` and `LiveState` | One dark strip component, same ten states and the same real signals. No new signal is invented, "Checking" is still not guessed. |
| `StatusLine` | Visually hidden, kept for screen readers. |
| Notices | One slot with a priority queue. No new server data. |
| Conversation | A sheet from the strip. Needs message times: `GET /v1/jobs/{wo}/turns` already returns `created_at` for each turn, so no API change. Job events come from the existing draft and actions data. |
| Copy | New keys (conversation title, close, today, gap labels, step line, "next") in English, Roman and native script. The English-only "Recent conversation" goes. |

Web only. No frozen file and no server change, so no change request.

## Checks when built

A positive and a negative test per state and per notice priority; no more than one notice visible at once; conversation shows times, gap pills and the newest at the bottom; the strip never clips Hindi or Telugu at 320 px; contrast of every state word on the ink; tap sizes; reduced motion; screen reader order (state, notice, order); the sheet does not slide under the button bar; header height under 140 px at 390 px; browser pass at 320, 390 and 430 px in English, Hindi and Telugu; a live Gemini run to see the real state changes (not yet done for any screen).

## Open points for the owner

1. Chat button in the state strip (my recommendation), or a button in the bottom bar?
2. Time format: plain 24 hour "10:42" in every language (my recommendation, shortest and unambiguous), or the 12 hour form with native morning and evening words?
3. Show job events (sent to manager, manager said no, saved) inside the conversation as pills? I recommend yes.
4. Is the stopwatch while waiting for the manager still wanted? I kept it.
5. Phase: build after the native wording review, or now in English and Roman first?

## Follow-up, 6 Dec 2026: ticks and a calmer header

The owner found the header still crowded. Changes: the four thin segments became four joined marks with the same ticks as the example on the first page (a tick for a done step, a ring for the current one, an empty circle for what is left, an amber ring when stepped back). The step line sits beside the marks, not under them. On a phone the "next" label is dropped, and a sent or saved time stays. The state is a rounded pill, not a bar with a divider, and the chat button no longer shows a count of 0. The header on the first job screen is 93 px at 390 px, down from 114 px.
