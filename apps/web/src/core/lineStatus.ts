// Which order lines the server's rule results name, so each line can carry a mark. Display only:
// the server decides what blocks an order or needs a manager; this only places its findings on
// the lines they are about.
//
// A finding has no part field. A stock block lists its choices as "PART@WAREHOUSE", and the other
// per-part findings start their message with the part id ("PT-01 was replaced on ..."). A finding
// that names no line on the order stays an order-level finding.

import type { DraftModel, FindingRow } from "./draftModel";

export type LineTone = "ok" | "warn" | "stop";
export type LineReason = "stock" | "repeat" | "coverage" | null;

export interface LineStatus {
  tone: LineTone;
  reason: LineReason;
}

export interface SourceChoice {
  partId: string;
  warehouseId: string;
}

export function choicesOf(finding: FindingRow): SourceChoice[] {
  return finding.options.flatMap((option) => {
    const [partId, warehouseId] = option.split("@");
    return partId && warehouseId ? [{ partId, warehouseId }] : [];
  });
}

function partOf(finding: FindingRow, partIds: ReadonlySet<string>): string | null {
  const fromOption = choicesOf(finding)[0]?.partId;
  if (fromOption && partIds.has(fromOption)) return fromOption;
  const first = finding.message.split(/[\s:]/)[0] ?? "";
  return partIds.has(first) ? first : null;
}

function reasonOf(code: string | null): LineReason {
  if (code === "INSUFFICIENT_STOCK") return "stock";
  if (code === "REPEAT_REPAIR") return "repeat";
  if (code === "NOT_COVERED") return "coverage";
  return null;
}

const RANK: Record<LineTone, number> = { ok: 0, warn: 1, stop: 2 };

// The worst finding on each line wins. A line the server said nothing about is ready.
export function lineStatuses(draft: DraftModel): Map<string, LineStatus> {
  const partIds = new Set(draft.lines.map((line) => line.partId));
  const out = new Map<string, LineStatus>();
  for (const line of draft.lines) out.set(line.partId, { tone: "ok", reason: null });
  for (const finding of draft.findings) {
    if (finding.severity === "info") continue;
    const part = partOf(finding, partIds);
    if (!part) continue;
    const tone: LineTone = finding.severity === "block" ? "stop" : "warn";
    if (RANK[tone] > RANK[out.get(part)?.tone ?? "ok"]) {
      out.set(part, { tone, reason: reasonOf(finding.code) });
    }
  }
  return out;
}

// Stock blocks that offer a choice of source, one entry per line.
export function stockChoices(
  draft: DraftModel,
): { partId: string; name: string; choices: SourceChoice[] }[] {
  const names = new Map(draft.lines.map((line) => [line.partId, line.name]));
  const out = new Map<string, SourceChoice[]>();
  for (const finding of draft.findings) {
    if (finding.severity !== "block" || finding.code !== "INSUFFICIENT_STOCK") continue;
    for (const choice of choicesOf(finding)) {
      if (!names.has(choice.partId)) continue;
      out.set(choice.partId, [...(out.get(choice.partId) ?? []), choice]);
    }
  }
  return [...out].map(([partId, choices]) => ({
    partId,
    name: names.get(partId) ?? partId,
    choices,
  }));
}

// Blocks that are about the whole order (a client limit, or one the screen has no words for).
export function orderLevelBlocks(draft: DraftModel): FindingRow[] {
  const partIds = new Set(draft.lines.map((line) => line.partId));
  return draft.findings.filter(
    (f) => f.severity === "block" && f.code !== "INSUFFICIENT_STOCK" && !partOf(f, partIds),
  );
}
