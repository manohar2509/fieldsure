// The job screen's conversation as one story: what was said and the steps that happened between,
// each with its time. Pure functions, so the order and the grouping are tested without a screen.

import type { AgentAction, WorkOrderTurn } from "./api";

export type EventKey = "sent" | "yes" | "no" | "saved";

export type TimelineItem =
  | { kind: "message"; id: string; who: "user" | "model"; text: string; at: number }
  | { kind: "event"; id: string; key: EventKey; at: number }
  | { kind: "gap"; id: string; at: number };

// How many messages the sheet keeps. Older ones are in the job details.
export const CHAT_LIMIT = 20;

// A pause longer than this gets its own time mark between two items.
export const GAP_MS = 2 * 60 * 1000;

// The server writes these action summaries in English, and they are the only handle on which step
// happened: the action kind says "human" for both a request and a decision. The sentences are
// fixed by `workflows/approvals.py` and `workflows/commit.py`. Only the match is used here; what
// the person reads comes from the language catalogue.
export function eventKey(action: AgentAction): EventKey | null {
  if (action.kind === "commit" && action.outcome === "allowed") return "saved";
  if (action.kind !== "human") return null;
  if (/^Asked the manager/i.test(action.summary)) return "sent";
  if (/^The manager approved/i.test(action.summary)) return "yes";
  if (/^The manager said no/i.test(action.summary)) return "no";
  return null;
}

// Clock time as the phone shows it, 24 hour and Latin digits in every language: "10:42".
export function clockOf(value: number | string | Date): string {
  const date = value instanceof Date ? value : new Date(value);
  if (Number.isNaN(date.getTime())) return "";
  return date.toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit", hour12: false });
}

const startOfDay = (ms: number) => {
  const date = new Date(ms);
  date.setHours(0, 0, 0, 0);
  return date.getTime();
};

export const isToday = (ms: number, now = Date.now()) => startOfDay(ms) === startOfDay(now);

// The last `limit` messages with the steps that fall inside their time span, oldest first, and a
// time mark wherever two neighbours are more than two minutes apart.
export function buildTimeline(
  turns: readonly WorkOrderTurn[],
  actions: readonly AgentAction[],
  limit = CHAT_LIMIT,
): TimelineItem[] {
  const messages: TimelineItem[] = turns
    .map((turn) => ({
      kind: "message" as const,
      id: `m:${turn.id}`,
      who: turn.speaker,
      text: turn.text,
      at: Date.parse(turn.created_at),
    }))
    .filter((item) => Number.isFinite(item.at))
    .sort((a, b) => a.at - b.at)
    .slice(-limit);
  const from = messages[0]?.at ?? 0;
  const events: TimelineItem[] = [];
  for (const action of actions) {
    const key = eventKey(action);
    const at = Date.parse(action.at);
    if (!key || !Number.isFinite(at) || at < from) continue;
    events.push({ kind: "event", id: `e:${action.seq}`, key, at });
  }
  const merged = [...messages, ...events].sort((a, b) => a.at - b.at);
  const out: TimelineItem[] = [];
  for (const item of merged) {
    const before = out[out.length - 1];
    if (before && item.kind === "message" && item.at - before.at > GAP_MS) {
      out.push({ kind: "gap", id: `g:${item.id}`, at: item.at });
    }
    out.push(item);
  }
  return out;
}

// The time of the newest step of one kind, or null. Used for "sent 10:42" and "saved 10:55".
export function latestEvent(actions: readonly AgentAction[], key: EventKey): number | null {
  let best: number | null = null;
  for (const action of actions) {
    if (eventKey(action) !== key) continue;
    const at = Date.parse(action.at);
    if (Number.isFinite(at) && (best === null || at > best)) best = at;
  }
  return best;
}
