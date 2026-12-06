// What a screen needs from a draft, derived from the API's DraftView. Display only: nothing here
// decides money or approval.

import type { DraftLine, DraftView } from "./api";
import { groupByPart } from "./portions";
import { formatRupees, formatRupeesShort } from "./money";
import { formatQty } from "./units";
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
  lineKind: "part" | "labour";
  source: string | null;
  qty: number;
  coverage: string;
  coverageCode: DraftLine["coverage"];
  billable: boolean;
  amount: string;
  // For the technician: "3 kg", "₹9,600", and the warehouse id the line is drawn from.
  qtyText: string;
  amountShort: string;
  warehouseId: string | null;
  // S1d: every source of this part with its quantity. One entry unless the server split the need.
  portions: { warehouseId: string | null; qty: number; qtyText: string }[];
}

// A rule result as the server sent it. The wording a technician reads comes from the code, not
// from `message`.
export interface FindingRow {
  rule: string;
  severity: "info" | "warn" | "block";
  code: string | null;
  message: string;
  options: string[];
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
  totalShort: string;
  remainingTotal: string | null;
  remainingShort: string | null;
  // Codes of the rule findings that explain why the manager is asked.
  findingCodes: string[];
  // Codes of the findings that ask for a manager (severity warn), and whether the server judged
  // the draft at all (an empty list from a draft that was not evaluated says nothing).
  warnCodes: string[];
  blockCodes: string[];
  findings: FindingRow[];
  // An earlier approval was granted and then voided by a change to the order.
  voidedApproval: boolean;
  // The newest approval decision, "approved" or "rejected", or null when there is none.
  lastDecision: string | null;
  // The manager's note on a "no" to this version, or null (CR29).
  rejectionNote: string | null;
  notes: string;
  allowedTools: string[];
}

function newestDecision(approvals: DraftView["approvals"]): string | null {
  let newest: DraftView["approvals"][number] | null = null;
  for (const a of approvals) {
    if (!newest || Date.parse(a.decided_at) >= Date.parse(newest.decided_at)) newest = a;
  }
  return newest?.decision ?? null;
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
    lines: groupByPart(view.lines).map(({ line, portions }) => ({
      partId: line.part_id,
      name: line.name,
      unit: line.unit,
      lineKind: line.line_kind ?? "part",
      source: line.warehouse_id ?? null,
      qty: line.qty,
      coverage: COVERAGE_LABEL[line.coverage],
      coverageCode: line.coverage,
      billable: line.billable,
      amount: formatRupees(line.amount_paise),
      qtyText: formatQty(line.qty, line.unit),
      amountShort: formatRupeesShort(line.amount_paise),
      warehouseId: portions.length > 1 ? null : (line.warehouse_id ?? null),
      portions: portions.map((p) => ({
        warehouseId: p.warehouse_id ?? null,
        qty: p.qty,
        qtyText: formatQty(p.qty, p.unit),
      })),
    })),
    total: formatRupees(view.total_paise),
    totalShort: formatRupeesShort(view.total_paise),
    remainingTotal:
      view.remaining_total_paise == null ? null : formatRupees(view.remaining_total_paise),
    remainingShort:
      view.remaining_total_paise == null ? null : formatRupeesShort(view.remaining_total_paise),
    findingCodes: (view.findings ?? []).flatMap((f) => (f.code ? [f.code] : [])),
    warnCodes: (view.findings ?? []).flatMap((f) =>
      f.severity === "warn" && f.code ? [f.code] : [],
    ),
    blockCodes: (view.findings ?? []).flatMap((f) =>
      f.severity === "block" && f.code ? [f.code] : [],
    ),
    findings: (view.findings ?? []).map((f) => ({
      rule: f.rule,
      severity: f.severity,
      code: f.code ?? null,
      message: f.message,
      options: f.options ?? [],
    })),
    voidedApproval: view.approvals.some((a) => a.decision === "approved" && a.superseded),
    lastDecision: newestDecision(
      view.approvals.filter((a) => a.version === view.version && !a.superseded),
    ),
    rejectionNote:
      view.approvals.find(
        (a) => a.decision === "rejected" && !a.superseded && a.version === view.version && a.note,
      )?.note ?? null,
    notes: view.notes,
    allowedTools: view.allowed_tools,
  };
}

export type LineChange = "added" | "changed";

export interface LineDiff {
  marks: Map<string, LineChange>;
  // The line as it was in the version before, for a line that changed.
  before: Map<string, LineRow>;
  removed: LineRow[];
}

const sameLine = (a: LineRow, b: LineRow) =>
  a.qty === b.qty &&
  a.warehouseId === b.warehouseId &&
  a.portions.length === b.portions.length &&
  a.portions.every(
    (p, i) => p.warehouseId === b.portions[i]?.warehouseId && p.qty === b.portions[i]?.qty,
  ) &&
  a.coverageCode === b.coverageCode &&
  a.amount === b.amount;

// What changed between two versions of the same draft's lines, for the card that marks it. Display
// only: it says nothing about money or approval.
export function diffLines(previous: LineRow[], next: LineRow[]): LineDiff {
  const before = new Map(previous.map((line) => [line.partId, line]));
  const marks = new Map<string, LineChange>();
  const changedFrom = new Map<string, LineRow>();
  for (const line of next) {
    const old = before.get(line.partId);
    if (!old) marks.set(line.partId, "added");
    else if (!sameLine(old, line)) {
      marks.set(line.partId, "changed");
      changedFrom.set(line.partId, old);
    }
  }
  const kept = new Set(next.map((line) => line.partId));
  return { marks, before: changedFrom, removed: previous.filter((line) => !kept.has(line.partId)) };
}
