// What a screen needs from a draft, derived from the API's DraftView. Display only: nothing here
// decides money or approval.

import type { DraftLine, DraftView } from "./api";
import { formatRupees } from "./money";
import { isPhase, type Phase } from "./vocab";

export const PHASE_LABEL: Record<Phase, string> = {
  IDLE: "No draft yet",
  DRAFTING: "Drafting",
  AWAITING_APPROVAL: "Manager review pending",
  APPROVED: "Approved, waiting for read-back",
  READING_BACK: "Reading back",
  AWAITING_CONFIRMATION: "Waiting for your confirmation",
  COMMITTED: "Repair authorised",
  CLOSED: "Closed",
};

const COVERAGE_LABEL: Record<DraftLine["coverage"], string> = {
  covered: "Covered by contract",
  excluded: "Customer pays",
  unknown: "Coverage not known",
};

// Phases in which the draft is held and the technician must not be told it is ready.
export const BLOCKING_PHASES: readonly Phase[] = ["AWAITING_APPROVAL"];

export interface LineRow {
  partId: string;
  name: string;
  unit: string;
  source: string | null;
  qty: number;
  coverage: string;
  billable: boolean;
  amount: string;
}

export interface DraftModel {
  kind: string;
  draftId: string;
  workOrderId: string;
  version: number;
  canonicalHash: string;
  shortHash: string;
  phase: Phase | null;
  phaseLabel: string;
  blocking: boolean;
  lines: LineRow[];
  total: string;
  remainingTotal: string | null;
  notes: string;
  allowedTools: string[];
}

export const shortHash = (hash: string) => hash.slice(0, 8);

export function toDraftModel(view: DraftView): DraftModel {
  const phase = isPhase(view.phase) ? view.phase : null;
  return {
    kind: view.kind,
    draftId: view.draft_id,
    workOrderId: view.work_order_id,
    version: view.version,
    canonicalHash: view.canonical_hash,
    shortHash: shortHash(view.canonical_hash),
    phase,
    phaseLabel:
      view.kind === "cancel" && phase === "COMMITTED"
        ? "Cancellation saved"
        : phase
          ? PHASE_LABEL[phase]
          : view.phase,
    blocking: phase !== null && BLOCKING_PHASES.includes(phase),
    lines: view.lines.map((line) => ({
      partId: line.part_id,
      name: line.name,
      unit: line.unit,
      source: line.warehouse_id ?? null,
      qty: line.qty,
      coverage: COVERAGE_LABEL[line.coverage],
      billable: line.billable,
      amount: formatRupees(line.amount_paise),
    })),
    total: formatRupees(view.total_paise),
    remainingTotal:
      view.remaining_total_paise == null ? null : formatRupees(view.remaining_total_paise),
    notes: view.notes,
    allowedTools: view.allowed_tools,
  };
}
