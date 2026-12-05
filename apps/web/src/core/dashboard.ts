// Figures from GET /v1/dashboard, and how they read on screen. The server decides every number;
// this file only turns them into words. A figure the server could not compute is null, and it
// reads "Not available", never 0.

import type { components } from "../api/schema.gen";

export type ManagerDashboard = components["schemas"]["ManagerDashboard"];
export type OpsDashboard = components["schemas"]["OpsDashboard"];
export type TeamMember = components["schemas"]["TeamMember"];
export type RepeatRepair = components["schemas"]["RepeatRepair"];
export type JobsByState = components["schemas"]["JobsByState"];

export const NOT_AVAILABLE = "Not available";

// "4 min", "1 h 5 min", "3 days". Under a minute reads "under 1 min". Null reads "Not available".
export function ageLabel(seconds: number | null | undefined): string {
  if (seconds === null || seconds === undefined || !Number.isFinite(seconds) || seconds < 0)
    return NOT_AVAILABLE;
  const minutes = Math.floor(seconds / 60);
  if (minutes < 1) return "under 1 min";
  if (minutes < 60) return `${minutes} min`;
  const hours = Math.floor(minutes / 60);
  if (hours < 24) {
    const rest = minutes % 60;
    return rest ? `${hours} h ${rest} min` : `${hours} h`;
  }
  const days = Math.floor(hours / 24);
  return `${days} ${days === 1 ? "day" : "days"}`;
}

export type AgeBand = "fresh" | "waiting" | "late";

// Under 5 minutes, 5 to 15, over 15: the same bands the server counts.
export function ageBand(seconds: number): AgeBand {
  if (seconds < 300) return "fresh";
  if (seconds <= 900) return "waiting";
  return "late";
}

export function secondsSince(iso: string, now: number): number {
  const at = Date.parse(iso);
  return Number.isFinite(at) ? Math.max(0, Math.floor((now - at) / 1000)) : 0;
}

export function clockTime(iso: string | null | undefined): string {
  if (!iso) return NOT_AVAILABLE;
  const at = new Date(iso);
  if (Number.isNaN(at.getTime())) return NOT_AVAILABLE;
  return at.toLocaleString("en-GB", {
    day: "numeric",
    month: "short",
    hour: "2-digit",
    minute: "2-digit",
  });
}

export const JOB_STATES: { key: keyof JobsByState; label: string; tone: string }[] = [
  { key: "open_pool", label: "In the open pool", tone: "pool" },
  { key: "open", label: "Open", tone: "open" },
  { key: "drafting", label: "Draft in progress", tone: "draft" },
  { key: "waiting_on_manager", label: "Waiting on a manager", tone: "manager" },
  { key: "waiting_for_confirmation", label: "Waiting for confirmation", tone: "confirm" },
  { key: "authorised", label: "Authorised", tone: "auth" },
  { key: "completion_review", label: "Completion review", tone: "review" },
  { key: "completed", label: "Completed", tone: "done" },
  { key: "cancelled", label: "Cancelled", tone: "cancel" },
];

export function stateLabel(state: TeamMember["state"]): {
  text: string;
  tone: "ok" | "warn" | "neutral";
} {
  if (state === "on_call") return { text: "On a call", tone: "ok" };
  if (state === "waiting_on_manager") return { text: "Waiting on a manager", tone: "warn" };
  return { text: "Idle", tone: "neutral" };
}
