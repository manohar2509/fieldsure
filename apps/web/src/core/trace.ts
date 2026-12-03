// One row of the /ops timeline, from one event on the stream.

import type { CoreEvent } from "./sse";

export interface TraceRow {
  id: number;
  name: string;
  workOrderId: string;
  correlationId: string;
  version: number | null;
  time: string;
}

export const MAX_TRACE_ROWS = 500;

export function toTraceRow(id: number, event: CoreEvent): TraceRow {
  return {
    id,
    name: event.event,
    workOrderId: event.work_order_id ?? "",
    correlationId: event.correlation_id ?? "",
    version: event.version ?? null,
    time: event.ts ? clock(event.ts) : "",
  };
}

// HH:MM:SS.mmm in the viewer's time zone.
function clock(iso: string): string {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return iso;
  const pad = (n: number, width = 2) => String(n).padStart(width, "0");
  return `${pad(date.getHours())}:${pad(date.getMinutes())}:${pad(date.getSeconds())}.${pad(date.getMilliseconds(), 3)}`;
}

// Newest first, bounded so a long session does not grow without limit.
export function addRow(rows: TraceRow[], row: TraceRow): TraceRow[] {
  return [row, ...rows].slice(0, MAX_TRACE_ROWS);
}
