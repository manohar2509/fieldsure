// Which screen of the technician's job view to show. It comes from the draft phase and kind and
// from whether the server has opened a confirmation window; nothing here decides anything.

import type { DraftModel } from "./draftModel";
import type { JobContext } from "./api";
import { isPhase } from "./vocab";

export type Stage = "ready" | "basket" | "waiting" | "approved" | "decide" | "saved";

export function stageOf(draft: DraftModel | null, hasWindow: boolean): Stage {
  if (!draft) return "ready";
  switch (draft.phase) {
    case "AWAITING_APPROVAL":
      return "waiting";
    case "APPROVED":
      return "approved";
    case "READING_BACK":
    case "AWAITING_CONFIRMATION":
      return hasWindow ? "decide" : "approved";
    case "COMMITTED":
      return "saved";
    default:
      return draft.lines.length > 0 ? "basket" : "ready";
  }
}

export type JobStatusKey = "none" | "drafting" | "waiting" | "approved" | "decide" | "saved";

// A short plain status for a job card, from the phase the job list carries.
export function jobStatusKey(phase: string): JobStatusKey {
  if (!isPhase(phase)) return "drafting";
  switch (phase) {
    case "IDLE":
      return "none";
    case "DRAFTING":
      return "drafting";
    case "AWAITING_APPROVAL":
      return "waiting";
    case "APPROVED":
      return "approved";
    case "READING_BACK":
    case "AWAITING_CONFIRMATION":
      return "decide";
    case "COMMITTED":
    case "CLOSED":
      return "saved";
  }
}

// Phases in which the technician has something to look at or answer, so the job opens by itself.
export const ATTENTION_PHASES = [
  "AWAITING_APPROVAL",
  "APPROVED",
  "READING_BACK",
  "AWAITING_CONFIRMATION",
];

export type SourceKind = "van" | "depot" | "procurement";

// What kind of place each warehouse id is, from the job's stock lines. Display only.
export function warehouseKinds(context: JobContext | null): Record<string, SourceKind> {
  const kinds: Record<string, SourceKind> = {};
  for (const line of context?.stock ?? []) kinds[line.warehouse_id] = line.warehouse_kind;
  return kinds;
}

// Depot parts the technician still has to collect: reserved at a depot, not yet in the van.
// The server decides; this only reads the job context to show the Collected button.
export function partsToCollect(
  context: JobContext | null,
  kinds: Record<string, SourceKind>,
): string[] {
  return (context?.reservation_lines ?? [])
    .filter(
      (line) =>
        line.reserve &&
        kinds[line.warehouse_id] === "depot" &&
        line.remaining_qty > 0 &&
        line.dispatched_qty === 0,
    )
    .map((line) => line.name);
}

export interface WaitingPart {
  name: string;
  min: number | null;
  max: number | null;
}

// Procurement parts that have not arrived. The server owns the state; the technician cannot
// change it. Display only.
export function partsWaiting(context: JobContext | null): WaitingPart[] {
  if (context?.status !== "authorised") return [];
  return (context.reservation_lines ?? [])
    .filter((l) => l.fulfilment && l.fulfilment !== "received" && l.remaining_qty > 0)
    .map((l) => ({ name: l.name, min: l.eta_days_min ?? null, max: l.eta_days_max ?? null }));
}

// "2 to 3": the widest range among the parts that wait. Empty when no range is known.
export function waitingRange(parts: WaitingPart[]): { min: number; max: number } | null {
  const mins = parts.map((p) => p.min).filter((v): v is number => v !== null);
  const maxs = parts.map((p) => p.max).filter((v): v is number => v !== null);
  if (!mins.length || !maxs.length) return null;
  return { min: Math.max(...mins), max: Math.max(...maxs) };
}
