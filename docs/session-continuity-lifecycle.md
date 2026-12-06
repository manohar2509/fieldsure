# Session continuity: the full lifecycle

This guide explains how a technician's job conversation survives browser reconnects and how FieldSure keeps conversation continuity separate from business authority. The implementation is merged and deployed to staging; the final section lists what has and has not been accepted live.

## The three layers

| Layer | What it remembers | Who owns it | What happens on reconnect |
|---|---|---|---|
| **Business record** | Job, draft and version, approval, inventory decision, confirmation window, receipt and audit facts | Postgres | Read current facts again. Postgres decides what is true and what may happen. |
| **Conversation record** | ADK session identity, conversation events, and the server-maintained business-state projection | ADK SessionService, associated with the job and technician | Reuse the same ADK session after a clean drain. Use a linked generation if safe reuse cannot be established. |
| **Live voice connection** | Active audio stream and Gemini Live context | ADK/Gemini Live API | Reconnect with an eligible provider resumption handle when possible; otherwise open fresh provider context. |
| **Safety epoch** | Which browser connection, turn and utterance may act now | FieldSure Core and Postgres | Create a fresh epoch for each application connection. Old calls and confirmation windows do not carry authority into it. |

The ADK session is durable conversation memory. A Gemini Live connection is the active voice stream. They are related, but they are not the same session and do not have the same lifetime. Postgres is the authority for business actions; neither model memory nor ADK state can approve or commit a transaction.

## Lifecycle at a glance

```mermaid
flowchart TD
    A[Technician opens a job] --> B[Authenticate actor and verify job assignment]
    B --> C[Create a fresh FieldSure safety epoch]
    C --> D{Find the authorised job conversation}
    D -->|First use| E[Create conversation registry entry and ADK session]
    D -->|Existing conversation| F[Check generation, ownership and prior drain]
    E --> G[Read current job, draft and approval facts from Postgres]
    F --> H{Was previous writer drained cleanly?}
    H -->|Yes| I[Reuse the same ADK session]
    H -->|No or uncertain| J[Create linked ADK generation; fence old writer]
    I --> G
    J --> G
    G --> K[Refresh ADK business projection from authoritative facts]
    K --> L{Is saved Gemini handle recent and config-compatible?}
    L -->|Yes| M[Attempt Gemini Live resumption]
    M --> N{Provider accepts handle?}
    N -->|Yes| O[Continue voice conversation]
    N -->|No| P[Retry once with fresh Gemini context]
    L -->|No| P
    P --> Q[Give fresh context bounded labelled ADK text history and current facts]
    Q --> O
    O --> R[Fresh speech is reduced; fenced tools call server workflows]
    R --> S[Postgres rechecks versions, ownership, policy and confirmation]
    S --> O
    O --> T[Browser disconnects or session ends]
    T --> U[Close safety epoch and drain runner]
    U --> V{Drain healthy and no pending tool calls?}
    V -->|Yes| W[Mark conversation reusable and checkpoint eligible handle]
    V -->|No| X[Mark unsafe for shared reuse; discard handle eligibility]
    W --> Y[Next connection gets a new safety epoch and can reuse ADK]
    X --> Z[Next connection is fenced into a linked ADK generation]
```

## Step by step

### 1. Opening a job

1. Core authenticates the technician and checks that the account is active and the technician is allowed to use the job.
2. Core creates a new **safety epoch** for this browser voice connection. That epoch fences tool calls to the current connection and turn.
3. Core finds or allocates the conversation registered for this job and technician. The registry prevents a browser-provided ID from choosing another person's conversation.
4. On first use, Core creates the ADK session. On a later connection, it reuses the existing ADK session only if the stored identity and prior connection state allow it.
5. Core reads the current business facts from Postgres and refreshes ADK's `business` projection. This is a small state reconciliation, not a replay of the entire Postgres transcript archive.

### 2. Starting or resuming Gemini Live

1. Core checks whether the saved Gemini handle belongs to the current ADK generation, is recent (currently up to ten minutes), and matches the model/configuration fingerprint.
2. If eligible, ADK attempts to resume Gemini Live using that handle. A handle is an opaque provider checkpoint, not an authorization token and not the ADK session ID.
3. If there is no eligible handle, or Gemini rejects it, ADK makes one fresh-provider attempt. The job's ADK conversation and Postgres draft remain intact.
4. Fresh provider context is bounded: it gets a small labelled text history from ADK (up to six snippets / 1,200 characters) and current server facts. Historical tool calls, audio, and confirmation utterances are excluded. Current server facts override stale conversational recollection.
5. When Gemini sends a newer resumption checkpoint, Core stores it server-side with sequence, timestamp and configuration identity. Raw handles are not exposed to the browser and are redacted from known logs.

A browser reconnect can therefore reuse the durable ADK conversation even when Gemini must start fresh. A fresh Gemini context does not mean a new draft or a new business transaction.

### 3. Acting during the conversation

1. The model proposes what it understood and may request a tool. It cannot write business records or authorize a transaction.
2. Before tool execution, the server binds the call to the safety epoch, turn and utterance that produced it. A restored or delayed call from an earlier connection is rejected as stale.
3. The tool/workflow checks current Postgres state, ownership, `expected_version`, policy and other applicable business rules. Stale requests fail closed; the server does not silently update their version.
4. The ADK `business` projection helps the conversation stay coherent, but it is only a projection. Manager decisions and other relevant changes refresh it; Postgres remains authoritative.
5. Confirmation remains server-controlled. Reconnect does not revive an old confirmation window or make an old “haan confirm” count as fresh speech. The server still requires its current read-back/playback and fresh confirmation rules.

### 4. Closing and reconnecting

When a browser connection ends, Core closes its safety epoch and drains the runner. If the drain is healthy and there are no pending tool calls, the conversation is marked reusable and the latest eligible Gemini checkpoint can be kept. On the next connection, Core creates a new safety epoch and reuses the same ADK session.

If the old runner may still be writing, or the drain/history state is unhealthy, Core does not let the new runner share that uncertain writer's ADK generation or Gemini handle. It creates a linked ADK generation, fences the old connection, rereads business facts from Postgres and restores the saved draft context. This protects against late writes being mixed into the replacement conversation.

## What the database migrations record

- **Migration 0009** adds the conversation registry and its link to a particular job, actor and application connection/safety session.
- **Migration 0010** adds the ADK generation and drain-health fields plus the server-side provider checkpoint metadata/handle fields.

These records coordinate identity and safe reuse across Core instances. They do not make Gemini's remote state permanent and do not turn ADK into the transaction database.

## What this design does not promise

- The Gemini Live provider session or resumption handle is not guaranteed to survive every disconnect, expire never, or be accepted on every attempt.
- Reusing an ADK session does not make a long Gemini context free. Live context can still be billed on later turns; history is bounded on fresh-provider fallback.
- Reading current job/draft/approval facts from Postgres is required for correctness. The system avoids replaying the full transcript archive, not reading business state.
- A database registry alone cannot prove a crashed remote runner has stopped. Uncertain writer handoff uses a separate generation and fences stale calls.
- This deployment does not establish full live end-to-end acceptance. Local real-Vertex lifecycle checks and separate managed-storage checks passed, but physical browser/microphone with Gemini, a combined managed-storage/Gemini/browser run and full staging voice/business-flow acceptance remain open. See the [deployment and acceptance record](session-continuity-deployment-2026-12-06.md) and [implementation evidence](session-resumption-completion.md).

## Related documents

- [Implementation, intercepts and evidence](session-resumption-completion.md)
- [Staging deployment and acceptance limits](session-continuity-deployment-2026-12-06.md)
- [Architecture, voice/session layers](architecture.md)
- [One-job conversation design](job-session-resumption-design.md)
