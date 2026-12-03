// Server-sent events over fetch. EventSource cannot send an Authorization header, and a token
// must never go in a URL, so the stream is read with a stream reader and parsed here.

import { RESYNC } from "./vocab";

export interface SseMessage {
  event: string;
  data: string;
}

// Splits chunks of text into messages. Comment lines (": ping") are heartbeats and are dropped.
export class SseParser {
  private buffer = "";
  private event = "message";
  private data: string[] = [];

  push(chunk: string): SseMessage[] {
    this.buffer += chunk;
    const lines = this.buffer.split(/\r\n|\n|\r/);
    this.buffer = lines.pop() ?? "";
    const messages: SseMessage[] = [];
    for (const line of lines) {
      if (line === "") {
        if (this.data.length > 0) messages.push({ event: this.event, data: this.data.join("\n") });
        this.event = "message";
        this.data = [];
      } else if (line.startsWith("event:")) {
        this.event = line.slice(6).trim();
      } else if (line.startsWith("data:")) {
        this.data.push(line.slice(5).replace(/^ /, ""));
      }
    }
    return messages;
  }
}

// The fields every event from Core carries (services/core/db/repo/bus.py), plus its own extras.
export interface CoreEvent {
  event: string;
  work_order_id?: string;
  draft_id?: string | null;
  version?: number | null;
  correlation_id?: string;
  ts?: string;
  [extra: string]: unknown;
}

export function parseEvent(message: SseMessage): CoreEvent | null {
  try {
    const parsed: unknown = JSON.parse(message.data);
    if (typeof parsed === "object" && parsed !== null && "event" in parsed) {
      return parsed as CoreEvent;
    }
  } catch {
    // A malformed payload is skipped; the next event or a resync repairs the screen.
  }
  return null;
}

export interface StreamHandlers {
  onEvent(event: CoreEvent): void;
  onResync(): void;
  onStatus(status: "connecting" | "open" | "closed"): void;
}

const RETRY_MS = 1000;

// Reads /v1/events until `signal` aborts. After a drop it reconnects and asks for a resync,
// because events sent while it was away are gone.
export async function streamEvents(
  token: string,
  handlers: StreamHandlers,
  signal: AbortSignal,
  fetchFn: typeof fetch = fetch,
  retryMs = RETRY_MS,
): Promise<void> {
  let first = true;
  while (!signal.aborted) {
    handlers.onStatus("connecting");
    try {
      const response = await fetchFn("/v1/events", {
        headers: { Authorization: `Bearer ${token}`, Accept: "text/event-stream" },
        signal,
      });
      if (!response.ok || !response.body)
        throw new Error(`event stream answered ${response.status}`);
      handlers.onStatus("open");
      if (!first) handlers.onResync();
      first = false;
      const parser = new SseParser();
      const decoder = new TextDecoder();
      const reader = response.body.getReader();
      for (;;) {
        const { done, value } = await reader.read();
        if (done) break;
        for (const message of parser.push(decoder.decode(value, { stream: true }))) {
          if (message.event === RESYNC) handlers.onResync();
          else {
            const event = parseEvent(message);
            if (event) handlers.onEvent(event);
          }
        }
      }
    } catch {
      if (signal.aborted) break;
    }
    if (signal.aborted) break;
    handlers.onStatus("closed");
    await new Promise<void>((resolve) => {
      const timer = setTimeout(resolve, retryMs);
      signal.addEventListener(
        "abort",
        () => {
          clearTimeout(timer);
          resolve();
        },
        { once: true },
      );
    });
  }
}
