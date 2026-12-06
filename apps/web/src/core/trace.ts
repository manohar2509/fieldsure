// One row of the /ops timeline, from one event on the stream.

import { sampleMs, seconds } from "./latency";
import type { RecentEvent } from "./api";
import type { CoreEvent } from "./sse";

export interface TraceRow {
  id: number;
  name: string;
  // The same event in plain words for a person who does not read event names.
  sentence: string;
  workOrderId: string;
  correlationId: string;
  version: number | null;
  time: string;
}

export const MAX_TRACE_ROWS = 500;

const text = (value: unknown): string => (typeof value === "string" ? value : "");

// One plain sentence for each event name in domain/events.py. The raw name stays available on
// hover. An unknown name is shown as it came.
export function sentence(event: CoreEvent): string {
  const v = event.version == null ? "" : ` (version ${event.version})`;
  switch (event.event) {
    case "draft.patched":
      return `The order was changed${v}`;
    case "work_order.assigned":
      return `Work order assignment was updated${v}`;
    case "voice.interrupted":
      return "The technician spoke over the agent and it stopped";
    case "rules.evaluated":
      return "The rules were checked";
    case "approval.requested":
      return `Sent to the manager for approval${v}`;
    case "approval.decided": {
      const decision = text(event["decision"]);
      if (decision === "approved") return `The manager approved${v}`;
      if (decision === "rejected") return `The manager said no${v}`;
      return `The manager decided${v}`;
    }
    case "approval.superseded":
      return "An earlier approval no longer counts because the order changed";
    case "confirmation.window": {
      const state = text(event["state"]);
      if (state === "opened") return "The read-back started and the confirm window opened";
      if (state === "armed")
        return "The read-back finished and the window is waiting for the confirm words";
      if (state === "closed") {
        const reason = text(event["reason"]);
        if (reason === "expired") return "The confirm window ran out";
        if (reason === "superseded") return "The confirm window closed because the order changed";
        return "The confirm window closed";
      }
      return "The confirm window changed";
    }
    case "confirmation.accepted":
      return "The technician's confirmation was accepted";
    case "commit.done":
      return `Saved to the database${v}`;
    case "commit.rejected": {
      const code = text(event["code"]);
      return `The save was refused${code ? `: ${code}` : ""}`;
    }
    case "draft.completion_proposed":
      return `A completion was proposed${v}`;
    case "draft.credit_note_proposed":
      return `A credit note was proposed${v}`;
    case "draft.cancel_proposed":
      return `A cancellation was proposed${v}`;
    case "cancellation.fyi":
      return "A cancellation was saved";
    case "erp.sync": {
      const status = text(event["status"]);
      return status
        ? `The office system update is ${status.toLowerCase()}`
        : "The office system was updated";
    }
    case "report.ready":
      return "The service report is ready";
    case "latency.sample": {
      const ms = sampleMs(event);
      return ms === null ? "A timing sample was recorded" : `The agent replied in ${seconds(ms)}`;
    }
    case "erp.delivery_retry":
      return "Ops retried a failed office system delivery";
    case "agent.action":
      return text(event["summary"]) || "The agent took a step";
    case "procurement.updated":
      return "A part to order changed state";
    case "cost.sample":
      return "A cost sample was recorded";
    default:
      return event.event;
  }
}

export function toTraceRow(id: number, event: CoreEvent): TraceRow {
  return {
    id,
    name: event.event,
    sentence: sentence(event),
    workOrderId: event.work_order_id ?? "",
    correlationId: event.correlation_id ?? "",
    version: event.version ?? null,
    time: event.ts ? clock(event.ts) : "",
  };
}

// One stored decision from the recent-events read, shaped like a live event.
export function fromRecent(id: number, row: RecentEvent): TraceRow {
  const at = new Date(row.at);
  const base = toTraceRow(id, {
    event: row.event,
    work_order_id: row.work_order_id,
    correlation_id: row.correlation_id,
    version: row.version,
    decision: row.decision,
    ts: row.at,
  });
  // These are often from an earlier day, so the time says the day too.
  return Number.isNaN(at.getTime())
    ? base
    : {
        ...base,
        time: `${at.toLocaleDateString("en-GB", { day: "numeric", month: "short" })}, ${base.time.slice(0, 5)}`,
      };
}

// HH:MM:SS.mmm in the viewer's time zone.
export function clock(iso: string): string {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return iso;
  const pad = (n: number, width = 2) => String(n).padStart(width, "0");
  return `${pad(date.getHours())}:${pad(date.getMinutes())}:${pad(date.getSeconds())}.${pad(date.getMilliseconds(), 3)}`;
}

// Newest first, bounded so a long session does not grow without limit.
export function addRow(rows: TraceRow[], row: TraceRow): TraceRow[] {
  return [row, ...rows].slice(0, MAX_TRACE_ROWS);
}
