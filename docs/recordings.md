# Replaying previous conversations: design and cost study

Written 5 Dec 2026 by the `recordings-design` session. Documents only: no code, no frozen file changed. The owner decides retention and access; this file designs and prices the choices. Not legal advice (section 3 lists what counsel must confirm).

## Summary

1. Today only text is kept: finished transcript turns in `work_order_turns` (read by `GET /v1/jobs/{id}/turns`, last 20) and the action rows in `audit_log` (`GET /v1/jobs/{id}/actions`). No audio is stored anywhere, and `docs/spec-v4.2.md` section 10.3 says voice is kept only for a consented eval set.
2. Storing audio is cheap. At 24 kbps Opus a 158 s transaction is about 0.5 MB. For 1,000 technicians (100 transactions each a month) the Cloud Storage bill is about USD 3 to 14 a month for 30 to 365 days of retention (central), up to about USD 38 in the high case. That is under 0.1 percent of the USD 0.18 Gemini cost of a transaction.
3. The cost is not the problem. Privacy is: a recording is voice of a named employee and may hold other people's speech. India's DPDP Act 2023 applies (notice, consent or a legitimate use, erasure when the purpose ends, security safeguards).
4. Regenerating the agent's voice from text (option c) saves nothing, because storing the agent audio costs less than one regeneration, and it replays words the technician never heard. Do not build it.
5. Recommendation: for the demo build option (a+), the transcript plus action timeline with times, in a "Conversation" sheet (no new storage, no new consent). For production build option (b): one stereo Opus file per session in a private Cloud Storage bucket behind a `RecordingStore` interface, technician-only access, a short retention (30 days proposed), consent shown in the app and spoken once, and a delete-my-recordings control.

## Decisions for the owner

| # | Decision | Proposed default | Why it matters |
|---|---|---|---|
| D1 | Do we record audio at all in production? | Yes, but off for the hackathon demo (build option a+) | Reverses spec 10.3 (voice kept only for a consented eval set) |
| D2 | Retention | 30 days, then deleted automatically. Technician can delete earlier | Longer costs little (section 4) but raises the legal and breach exposure |
| D3 | Who may listen | The technician, own jobs only. Manager and Ops: no | A manager hearing a technician is a surveillance question, not a feature |
| D4 | Consent wording and first-use spoken notice | Draft in section 3.3, needs counsel and native review in Hindi and Telugu | Consent must be clear, plain, specific |
| D5 | Is the transcript text also on the same retention? | Yes, same period (today it has none) | `work_order_turns` has no retention at all today |
| D6 | Manager and Ops can read turns and actions today (`READ_ALL_ROLES`). Keep that? | Owner to confirm | It is text, not audio, but it conflicts with the role isolation in AGENTS.md rule 9 |
| D7 | Use recordings for evaluation or training? | No. Separate opt-in, separate bucket | Purpose limitation |

## 1. What exists today (evidence)

| Item | Fact | Source |
|---|---|---|
| Saved turns | Table `work_order_turns`: id, seq, work_order_id, actor_id, speaker (`user` or `model`), text, created_at. Finished input and output transcripts only, in the language spoken. No audio, no offsets, no duration | `services/core/db/tables.py:283` |
| When written | `turns.record_turn(...)` from the voice socket, off the audio loop, fail open | `services/core/voice/socket.py:242`, `services/core/db/repo/turns.py` |
| Read route | `GET /v1/jobs/{work_order_id}/turns`: last 20 turns. Allowed if the user is assigned to the job, or role is manager or ops (`READ_ALL_ROLES`) | `services/core/app/routes/jobs.py:51`, `services/core/db/repo/store.py:74` |
| Action timeline | `GET /v1/jobs/{id}/actions`: one `audit_log` row per step (heard, tool call, decision, human, confirmation, commit, ERP), short plain summaries, never audio | `services/core/db/repo/actions.py`, change request 25 |
| Technician screen | A fold "Recent conversation (n)" at the bottom of the job, last 6 bubbles. The action timeline has its own card | `apps/web/src/screens/Tech.tsx:508` |
| Audio path | Mic PCM 16 kHz in, model PCM 24 kHz out, relayed in the gateway. Frames of at most 32,000 bytes. Nothing persisted | `services/core/voice/socket.py:45`, `adk_adapter.py:204`, `docs/api.md` WS row |
| Retention | None. Turns live as long as the work order. The retention job is only a draft (`docs/strategy/data-and-analytics.md` CR draft B) | `docs/strategy/enterprise-integration.md` section 7 |
| Storage in infra | None for objects. `infra/gcp` creates Cloud SQL, Cloud Run, secrets. The only storage mention is a build role `roles/storage.objectViewer` | `infra/gcp/setup-iam.sh:41` |
| Platform pattern | Interfaces in `services/core/platform/` (`auth.py`, `email.py`), Google adapters in `services/core/platform/gcp/` and `services/core/voice/platform/gcp/` | AGENTS.md portability |

What is not stored: the technician's audio, the agent's audio, any offset that would line a turn up with sound, and any log of who read a transcript.

## 2. Options

| | (a) Transcript and action timeline, made richer | (b) Store the audio | (c) Regenerate the agent voice from text |
|---|---|---|---|
| What the technician gets | Read the exact words and see timed steps | Hear the real conversation, with the transcript aligned | Hear a new synthetic voice reading the saved text |
| Hears what the agent actually said (for example the quantity in the read-back) | No, reads it | Yes | No. A new voice speaking the text, possibly with different pronunciation or numbers wording |
| Privacy | Text only. Still personal data, still no retention rule | Highest: voice of a named person, background speech | Medium: stores technician audio or none, agent audio not stored |
| Cost | No new storage | USD 3 to 38 a month at 1,000 technicians (section 4) | Same storage for the technician track, plus a synthesis call on every replay. Price of speech synthesis **not read** by me |
| Build effort | Web only, about 1 to 2 days, no frozen file | Core, voice, web, infra, about 8 to 10 days (section 5.8) | Same as b plus a synthesis service and caching, more than b |
| Failure modes | None new | Storage down leaves a gap, handled in section 5.5 | Replay differs from what was said. For a product that sells "the server read back exactly this", that is a trust problem |
| Verdict | Build now (demo) | Build for production | Do not build |

Why (c) is not cheaper: a stereo Opus file of the whole 158 s session is about 0.5 MB, which costs about USD 0.00012 to keep for a year (Mumbai Standard storage, section 4). Any text to speech call on every replay costs more than that, and adds latency and a second model dependency. Saving the agent audio is the cheap path.

What a technician needs: to check what the agent said about a quantity, they need the real audio next to the words. The action timeline already holds the server's own wording of the read-back and the decision, so (a+) answers most questions. Audio adds the proof of what was spoken and heard, which matters when a dispute starts ("I never said 2 kg").

## 3. Privacy and legal for India

Not legal advice. Sources read on 5 Dec 2026 are marked. Quoted nothing long.

### 3.1 What the law says (read)

Official text of the Digital Personal Data Protection Act, 2023 (Gazette PDF, read from `https://www.prsindia.org/files/bills_acts/bills_parliament/2023/Digital_Personal_Data_Protection_Act,_2023.pdf`, 5 Dec 2026):

- Personal data is any data about an individual who is identifiable by or in relation to the data (section 2(t)). A recording of a named technician's voice qualifies, with or without the transcript. The Act does not use the word "biometric" in the text I searched.
- Consent must be free, specific, informed, unconditional and unambiguous, with a clear affirmative action, limited to data needed for the stated purpose (section 6(1)). Any part of a consent that breaks the Act is invalid to that extent (6(2)). A request for consent must be in clear plain language, available in English or any Eighth Schedule language, with the contact of a data protection officer or another person authorised to answer (6(3)). Consent can be withdrawn at any time and withdrawing must be about as easy as giving it (6(4)). That is why the profile switch for recordings must be as visible as the first-use card.
- A notice must come with or before the consent request (section 5).
- Legitimate uses without consent include processing for employment purposes (section 7(i)). Whether recording a field technician's conversation with a work tool counts as "employment purposes" is a legal question: confirm with counsel. Do not rely on it for voice capture of a personal kind.
- The fiduciary must take reasonable security safeguards (8(5)), report breaches to the Board and each affected person (8(6)), and erase data when consent is withdrawn or the purpose is no longer served, unless a law requires retention (8(7)). A processor must erase too.
- Data subjects have rights to information, correction and erasure, and grievance redress (sections 11 to 14, listed in the Act, not individually read).
- Penalties named by the official press note: up to INR 250 crore for failing reasonable security safeguards, up to INR 200 crore for not notifying a breach, up to INR 50 crore for other breaches (PIB note below).

Digital Personal Data Protection Rules, 2025 (PIB note of 17 Nov 2025, `https://static.pib.gov.in/WriteReadData/specificdocs/documents/2025/nov/doc20251117695301.pdf`, read 5 Dec 2026):

- Notified on 14 Nov 2025, with phased compliance over 18 months.
- Each fiduciary gives a separate, clear notice stating the specific purpose. A named contact for personal data queries must be shown.
- Breach: tell affected people without delay, in plain language, with what happened, the possible impact, steps taken and contact details.

Not read: the Rules' own text (rule numbers, exact dates per rule, the log retention period, erasure notice period). A secondary summary (SCC Online, `https://www.scconline.com/blog/post/2025/12/26/digital-personal-data-protection-rules-2025-key-highlights/`, read through a fetch summary, second hand) says the notice, security and erasure rules start 18 months after notification, about May 2027, and that erasure needs advance notice to the person (one source says 48 hours) and that logs are kept one year. **Treat all of that as unverified**; counsel must confirm which provisions are in force today (5 Dec 2026) and which start in 2027.

### 3.2 Design rules that follow

| Topic | Rule in this design |
|---|---|
| Purpose | One purpose: let the technician replay their own conversation. Not performance review, not training, not dispute evidence for the employer unless the owner and counsel add it and say so in the notice (D7) |
| Consent | Shown in the app at first use and again if the wording version changes, a clear tap on "I agree", refusal still lets the technician use the product (recording off). Withdraw any time in the profile. Consent version stored with every recording |
| Spoken notice | First session after consent: the agent says one line before recording starts ("This conversation is recorded so you can replay it. Say 'recording off' any time."). The wording is fixed text, not model made, and needs native review in Hindi and Telugu |
| Pause | A "recording off" control in the voice bar and by voice. While off, no audio is kept, and the gap is shown |
| Third parties | Plant rooms hold other people's voices. Notice tells the technician to avoid recording others. Retention stays short. A "report this recording" delete button for the technician. Counsel to say whether more is needed for people who did not consent |
| Retention | Fixed `retain_until` per recording (proposed 30 days). A bucket lifecycle rule is the backstop, the database row is the record. Cloud Storage lifecycle deletes by age but not on a promised schedule (read 5 Dec 2026, `https://docs.cloud.google.com/storage/docs/lifecycle`: actions are asynchronous, config changes can take up to 24 hours), so the app deletes at `retain_until` itself and the lifecycle rule is set a few days later as a safety net |
| Deletion | Technician deletes one or all. Delete removes the object and the row. Soft delete in Cloud Storage keeps deleted objects 7 days by default (same page), so the bucket must have soft delete disabled, or the delete is not a delete. Ops disabling a user triggers delete after the offboarding period the owner sets |
| Access | Technician only, own jobs. Every get or play is written to a new access log (who, when, which recording, result). No manager or Ops access by default (D3). If turned on later it is a separate permission that is itself logged and shown to the technician |
| Encryption | Cloud Storage encrypts at rest by default (not re-read today). Bucket is private with uniform access and public access prevention. Optional customer managed key later. In transit: HTTPS signed URLs |
| Residency | Bucket in asia-south1 (Mumbai), same region as Cloud SQL |
| Logs and breach | Access log kept at least the period counsel names. A breach runbook line for recordings |
| Model provider | Confirm with counsel and Google terms whether Gemini Live keeps any audio on its side. I did not read that. It is not changed by this feature |

### 3.3 Draft wording (needs counsel and native review)

English, for the consent card: "FieldSure can record your conversation with the agent so you can listen to it later. Only you can listen. Recordings are deleted after 30 days, or earlier if you delete them. Other people may be heard if they speak near you. You can turn this off at any time and keep using FieldSure." Buttons: "Allow recordings", "Not now". Contact line for questions and complaints (name and email from the owner). Spoken line at first session: "Recording is on so you can replay this later. Say recording off to stop."

### 3.4 For the owner to confirm with counsel

1. Is consent or the employment legitimate use (7(i)) the right basis for voice recording of employees, and is consent that is withdrawable enough for an employer.
2. Whether voice recordings need any extra care as sensitive or biometric adjacent data under Indian law, and whether the technician's employer or FieldSure is the data fiduciary (FieldSure may be the processor for a customer).
3. Handling of other people's speech captured in a plant room.
4. Retention period, log retention, erasure notice, and which Rules provisions are in force on which date.
5. Breach notification steps and who is the contact in the notice.
6. Whether the customer contract needs a data processing agreement for recordings.
7. Whether disclosure to a court or labour dispute can compel production, and what that means for a 30 day period.
8. Whether Gemini Live (Google) retains audio and under which terms.

## 4. Cost

Prices read in the Cloud Storage pricing page on 5 Dec 2026 (`https://cloud.google.com/storage/pricing`, region selector set to Mumbai, asia-south1, read in the browser pane because the page is client rendered):

| Item | Price | Note |
|---|---|---|
| Standard storage, Mumbai | USD 0.000027397 per GiB-hour, about **USD 0.020 per GiB-month** | Nearline in Mumbai is about USD 0.016 per GiB-month, not useful: it has a 30 day minimum |
| Class A operations (writes), Standard | USD 0.005 per 1,000 | The page has two Standard rows, 0.005 and 0.01. I took the lower one as regional. **Not confirmed which table row is regional** |
| Class B operations (reads) | USD 0.0004 per 1,000 | same caveat |
| Data transfer to internet, Asia destinations, first 10 TiB | USD 0.12 per GiB | Replays go to phones in India |
| Free tier | 5 GB-months Standard, 5,000 Class A, 50,000 Class B a month | North America regions only as listed |
| Delete operations | Free | |

Not read: whether egress from Cloud Storage in Mumbai to a Cloud Run service in Mumbai is free (the design avoids it by signing a URL the phone fetches directly), Cloud Logging cost for access logs, Cloud KMS if a custom key is chosen, Secret Manager and IAM Credentials call fees for signing.

### Audio size (calculated)

Opus is a speech codec. Voice at 16 to 24 kbps is common practice. I did not test quality on Hindi or Telugu speech with noise: that needs a listening test with the owner's recordings.

| Format | Rate | Per minute | 158 s transaction |
|---|---|---|---|
| Raw PCM 16 kHz in plus 24 kHz out | 32,000 plus 48,000 bytes per s | about 4.8 MB (1.9 plus 2.9) | 12.6 MB |
| Opus stereo (left technician, right agent), 24 kbps total | 3,000 bytes per s | 0.18 MB | **0.47 MB** |
| Opus, 16 kbps total | 2,000 bytes per s | 0.12 MB | 0.32 MB |

Session length comes from `docs/strategy/unit-economics.md` section 3: a complete transaction was 158 s of open sockets (run 2), the longer run 3 about 230 s. Assumptions: **0.5 MB** a transaction central (about 158 to 170 s), **1.0 MB** high (longer jobs, pauses, 24 kbps with headroom), **100 transactions per technician per month** (an assumption, not measured), the file as long as the open session.

### Monthly cost, steady state

Storage is ingest times the retention months. Operations assume 3 files per transaction (central) or 5 (high). Replays: 10 percent of transactions played once (central), every transaction played once (high). USD, rounded.

| Technicians | Retention | Central storage | Central total | High storage | High total |
|---|---|---|---|---|---|
| 10 | 30 d | 0.01 | 0.03 | 0.02 | 0.16 |
| 10 | 90 d | 0.03 | 0.05 | 0.06 | 0.20 |
| 10 | 365 d | 0.12 | 0.14 | 0.24 | 0.38 |
| 100 | 30 d | 0.10 | 0.31 | 0.20 | 1.62 |
| 100 | 90 d | 0.29 | 0.50 | 0.59 | 2.01 |
| 100 | 365 d | 1.19 | 1.40 | 2.38 | 3.80 |
| 1,000 | 30 d | 0.98 | 3.06 | 1.95 | 16.17 |
| 1,000 | 90 d | 2.93 | 5.02 | 5.86 | 20.08 |
| 1,000 | 365 d | 11.88 | 13.97 | 23.76 | 37.98 |

Totals include operations and egress. In the high case egress is the largest part, which is why signed URLs go to the browser and playback uses the compressed file, never raw PCM.

**Range: about USD 3 to 38 a month at 1,000 technicians, USD 0.3 to 3.8 at 100, and under USD 0.40 at 10.** One year of storage for one transaction is about USD 0.00012, or 0.07 percent of the USD 0.18 central Gemini cost. If audio were stored raw (12.6 MB), storage would be about 25 times higher (about 1.2 TiB a month of ingest at 1,000 technicians): encode before upload.

Encoding cost: Opus encoding runs far faster than real time, so a 160 s file is a few seconds of one CPU (an estimate, not measured), well under 1 percent of the Cloud Run cost per transaction in the unit economics file. Signing, logging and key costs are not priced.

## 5. Design

### 5.1 Principles

1. Recording is a side effect of a session. It never gates audio, tools or commit, and a failure never ends a session.
2. The database holds metadata. Audio lives only in object storage.
3. Core code sees a `RecordingStore` interface, not Google libraries (AGENTS.md portability).
4. Access is the technician's own jobs. Everything else is denied by default.

### 5.2 Data model (proposed, needs a schema change request)

Two new tables, a new migration. Exact column types follow `tables.py` helpers. No change to `work_order_turns`.

`voice_recordings` (one row per stored file; a long session has several segments):
`id uuid`, `work_order_id`, `actor_id` (the technician), `live_session_id`, `segment_no int`, `started_at`, `offset_ms int` (start within the session), `duration_ms int`, `codec text` (`opus`), `storage_key text` (an opaque key such as `rec/{id}.ogg`, never a name or job id), `size_bytes int`, `consent_version text`, `retain_until timestamptz`, `status text` (`recording`, `ready`, `gap`, `deleted`), `gap_reason text`, `marks jsonb` (list of `{turn_id, speaker, start_ms, end_ms}` that align `work_order_turns` rows to the audio), `deleted_at`, `created_at`.

`recording_access_log`: `id`, `recording_id`, `actor_id`, `action` (`list`, `url`, `delete`, `delete_all`), `result`, `at`. Insert only.

`voice_consents` (or columns on the user profile): `actor_id`, `version`, `granted_at`, `withdrawn_at`, `locale`.

Turn offsets are also needed. A turn is saved when finished, so the voice socket records `start_ms` and `end_ms` relative to the recording at that moment and writes them into `marks`. No column on `work_order_turns` is needed.

### 5.3 REST routes (need a `docs/api.md` change request)

| Method | Path | Who | Behaviour |
|---|---|---|---|
| GET | `/v1/jobs/{id}/recordings` | technician, own job | List segments: id, offset_ms, duration_ms, status, gap, marks, retain_until. No URL |
| POST | `/v1/recordings/{rid}/play` | technician, own job | Returns `{url, expires_in}`, a V4 signed URL valid for 5 minutes, and writes an access log row. POST because it has a side effect |
| DELETE | `/v1/recordings/{rid}` | technician, own | Deletes object and row, logs it |
| DELETE | `/v1/me/recordings` | technician | Deletes everything of mine, returns a count |
| PUT | `/v1/me/recording-consent` | technician | Body `{version, granted}`. Withdrawing also stops capture |

A job or recording not yours returns 404 `NOT_ASSIGNED` as today, so ids cannot be probed. Manager and Ops get 404 on all of them. A flag in settings (default off) is the only way to give them read access (D3), and each use is logged.

Signing: V4 signed URLs may be valid up to 7 days at most (read 5 Dec 2026, `https://docs.cloud.google.com/storage/docs/access-control/signed-urls`); use 5 minutes. A service account signs. The helper page says the signer needs the Service Account Token Creator role (it includes `signBlob`), and a key file is not required for the gcloud and Go paths; the Python sample text says it needs a key file and the page does not reconcile this (`https://docs.cloud.google.com/storage/docs/access-control/signing-urls-with-helpers`, read 5 Dec 2026). **Verify on Cloud Run with a spike before relying on keyless signing**, and prefer the IAM signBlob path so no key sits in the repo or a secret.

### 5.4 Interfaces and where code goes

- `services/core/platform/recordings.py`: protocol `RecordingStore` with `put(key, bytes, content_type)`, `signed_url(key, ttl_s)`, `delete(key)`, plus `NullRecordingStore` and a `LocalRecordingStore` for tests and docker compose. Same pattern as `email.py`.
- `services/core/platform/gcp/recordings_gcs.py`: the Cloud Storage adapter. The only place that imports `google.cloud.storage`.
- `services/core/voice/recorder.py`: `SessionRecorder` that takes audio taps and writes segments.
- `services/core/workflows/recordings.py`: list, play, delete, consent rules (thin routes call it).
- `services/core/db/repo/recordings.py`: SQLAlchemy Core only.
- `infra/gcp/setup-recordings.sh`: bucket in asia-south1, uniform access, public access prevention, soft delete disabled, lifecycle delete at 35 days, service account roles. Run only by the owner.

### 5.5 Capture in the voice gateway, and what it must never block

Tap points: mic frames (PCM 16 kHz) in the gateway receive loop before they go to Live, and model audio chunks (PCM 24 kHz) from the reader before they go to the browser. Both only call `recorder.offer(side, pcm, t_monotonic)`.

Rules:
1. `offer` is synchronous, copies nothing large, and puts the frame in a bounded `collections.deque` (cap about 10 s of audio per side). If full it drops the oldest frame and counts the drop. It never awaits and never raises.
2. A separate task drains the buffers every second, resamples both sides to 24 kHz, writes into a 60 s segment, encodes to Opus (library call in `asyncio.to_thread`), and uploads through `RecordingStore.put` with a 10 s timeout and two retries. The audio loop never waits for this task.
3. The recorder never touches the reducer, the Live session, tool calls, the confirmation window or the commit. No recording state enters the draft hash.
4. Storage down, timeout, encoder error or buffer overflow: the segment is marked `gap` with a reason, a log line is written and the session carries on. The technician sees "Not recorded" for that stretch. A recording failure is never shown as a voice error.
5. Capture starts only after a stored consent for the current version and after the spoken notice has finished. "Recording off" stops the tap at once.
6. On socket close, the last segment is flushed in the close path with a short timeout. Cloud Run may throttle CPU after the request ends, so the flush must finish before the handler returns, and a segment that did not finish is a `gap`. Check this on staging.
7. The tap adds memory (buffer cap plus one segment, under 3 MB) and one small copy per frame. Measure added p95 first-audio latency before enabling: the acceptance gate is no change within noise.

### 5.6 Technician screen: "Conversation" sheet

Opened from a "Conversation" row on the job (replaces the small fold). Mockup: `docs/ux/mockups/conversation-sheet.html` (375 by 812, three states: playing, first-use consent, gap and deleted).

- Top: title, job, duration, "Deletes on 4 Jan" line, a "Delete" link.
- Player: play and pause, a seek bar with turn ticks, speed 0.75, 1, 1.25, 1.5, skip back 10 s. Targets 48 px or more, per the design language.
- Transcript aligned to the audio: the current turn is highlighted and scrolls; tap a turn to seek there. Technician bubbles and agent bubbles as today.
- Action timeline rows inside the same list, tagged with their time ("0:12", from `audit_log.created_at` minus the session start), shown as server steps (heard, part found, contract, repeat repair, stock, limit, sent to manager, approved, read-back, saved). Tap a row to seek to the nearest turn.
- States: no consent (card with Allow and Not now), recording off for a stretch (grey "Not recorded" block), audio expired or deleted (text and timeline stay if text retention allows, else a plain message), offline (the text works from the last load, play needs a connection).
- Accessibility: every control has a text label, the transcript is selectable text, speed control reachable without a gesture, captions equal the transcript, nothing relies on colour.
- Without audio (option a+) the same sheet shows the timeline and transcript with times and no player.

### 5.7 Deletion

- Technician: delete one or all, effective at once (object and row).
- Automatic: a worker task deletes rows past `retain_until` and their objects; lifecycle rule at `retain_until` plus 5 days is the backstop.
- Offboarding: Ops disabling a user schedules deletion of their recordings after the period D2 sets.
- Withdrawing consent stops capture and offers "delete all my recordings now".
- Soft delete on the bucket stays off (section 3.2). Backups of Cloud SQL still hold metadata for their own period: say so in the notice.

### 5.8 Tasks (small enough for one agent each)

| # | Task | Files | Effort | Risk | Frozen or CR |
|---|---|---|---|---|---|
| R0 | Decide D1 to D7 and counsel review | `docs/recordings.md` | owner | n/a | none |
| R1 | Demo option a+: Conversation sheet with transcript and timed action rows, no audio. Needs turn and action times in one list: `GET /v1/jobs/{id}/actions` already has times, `/turns` has `created_at`, merge on the client | `apps/web/src/screens/Tech.tsx`, a new `components/ConversationSheet.tsx`, tests | 1 to 2 days | low | none |
| R2 | Schema: `voice_recordings`, `recording_access_log`, `voice_consents`, migration 0008 | `services/core/db/schema.sql`, `tables.py`, new migration | 0.5 day | low | **Frozen: schema.sql, change request 28** |
| R3 | API: five routes and doc rows, route and doc equality test | `services/core/app/routes/recordings.py`, `docs/api.md` | 1 day | medium | **Frozen: docs/api.md, change request 29** |
| R4 | `RecordingStore` interface, null and local stores, Cloud Storage adapter, signing spike on Cloud Run | `services/core/platform/recordings.py`, `platform/gcp/recordings_gcs.py`, tests with a fake | 1.5 days | medium (signing without a key file) | none |
| R5 | Workflows and repo: list, play (signed URL plus access log), delete, delete all, consent, retention sweep | `services/core/workflows/recordings.py`, `db/repo/recordings.py`, `tests/integrity` | 1.5 days | medium | none |
| R6 | Recorder in the voice gateway: taps, bounded buffers, segmenting, Opus encode, gap handling, spoken notice, recording off | `services/core/voice/recorder.py`, small hooks in `socket.py` and the gateway | 2 days | **high** (touches the live audio path) | none, but Voice owner approval; latency test on staging |
| R7 | Web: consent card, player with speed and seek, aligned transcript, delete controls, states, copy in en, hi, te | `apps/web/src/...`, `copy.tsx`, tests | 2 days | medium | none |
| R8 | Infra: bucket script, roles, soft delete off, lifecycle, retention sweep schedule | `infra/gcp/setup-recordings.sh`, `deploy.sh` env | 0.5 day | medium (cloud resources: owner runs it) | none |
| R9 | Measure: Opus quality on Hindi and Telugu clips, size per minute, added latency, cost per 100 sessions on staging | `docs/runbook.md` section, `eval/` | 1 day | low | none |

R1 has no dependency on the others and can ship alone. R2 and R3 are the two frozen file changes. R6 is the one that can hurt a live session: build it last, behind a setting that defaults off.

## 6. Recommendation

- **Hackathon demo: R1 only.** Replay as transcript plus timed action timeline. It is honest ("we keep text, not audio"), needs no consent change, no new storage, no frozen file, and the pitch can say audio replay is designed, priced and gated by consent. Do not record audio in the demo: judges and test users would speak, and the first-use consent and notice work is not done.
- **Production: option b**, one stereo Opus file per session segment in a private asia-south1 bucket, technician-only, 30 day retention, consent and spoken notice, delete controls, access log, signed URLs of 5 minutes. Build order: R2 and R3 (change requests), R4, R5, R8, R7, then R6 behind a flag after the latency check.
- Do not build option c.

What I could not read: the Rules' own text and dates, the Act's sections 11 to 14 individually, Gemini text to speech prices, Cloud Run to Cloud Storage same region egress, Cloud Logging and KMS prices, and a confirmed regional Class A and B operations row. Size numbers are calculated, not measured, and the 100 transactions a month per technician is an assumption.
