// What the manager screens need from an approval item, in words. Display only: the server sets the
// amounts, the limits and how far over each one a request is, and decides who may approve.

import type { ApprovalItem } from "../../core/api";
import type { Copy } from "../../core/copy";
import { formatRupeesShort } from "../../core/money";
import { groupByPart, splitWords } from "../../core/portions";
import { managerReason } from "../../core/reasons";
import { formatQty } from "../../core/units";
import type { Tone } from "../ui/Chip";

export type RequestLine = ApprovalItem["lines"][number];

export const identity = (item: ApprovalItem) =>
  `${item.draft_id}:${item.version}:${item.canonical_hash}`;

export interface RowChip {
  key: string;
  tone: Tone;
  text: string;
}

// Why this request needs a person, as short chips for the list. A limit the server says is crossed
// comes first, then the other findings. The chip words are fixed sentences, not model text.
export function reasonChips(copy: Copy, item: ApprovalItem, tech: string): RowChip[] {
  const chips: RowChip[] = [];
  if (item.caps.over_tech_paise > 0) {
    chips.push({ key: "tech", tone: "warn", text: copy.mgrx.chipOverTech(tech) });
  }
  if (item.caps.over_client_paise > 0) {
    chips.push({ key: "client", tone: "stop", text: copy.mgrx.chipOverClient });
  }
  // One chip per kind, even when several parts raise the same finding.
  const codes = new Set(item.reasons.map((reason) => reason.code));
  if (codes.has("REPEAT_REPAIR")) {
    chips.push({ key: "repeat", tone: "warn", text: copy.mgrx.chipRepeat });
  }
  if (codes.has("NOT_COVERED")) {
    chips.push({ key: "coverage", tone: "warn", text: copy.mgrx.chipCoverage });
  }
  return chips;
}

// The sentences under the amount: how far over each limit, from the server's figures.
export function overSentences(copy: Copy, item: ApprovalItem, tech: string): string[] {
  const sentences: string[] = [];
  const { over_tech_paise: tech_over, over_client_paise: client_over } = item.caps;
  if (tech_over > 0) {
    sentences.push(
      copy.mgrx.overTech(
        formatRupeesShort(tech_over),
        tech,
        formatRupeesShort(item.caps.tech_cap_paise),
      ),
    );
  }
  if (client_over > 0) {
    sentences.push(
      copy.mgrx.overClient(
        formatRupeesShort(client_over),
        formatRupeesShort(item.caps.client_cap_paise),
      ),
    );
  }
  return sentences.length > 0 ? sentences : [copy.mgrx.withinLimits];
}

// What the technician changed between the version the manager opened and the one that replaced it.
export function describeChange(copy: Copy, before: ApprovalItem, after: ApprovalItem): string[] {
  const was = new Map(groupByPart(before.lines).map(({ line }) => [line.part_id, line]));
  const now = new Map(groupByPart(after.lines).map(({ line }) => [line.part_id, line]));
  const said: string[] = [];
  for (const line of now.values()) {
    const old = was.get(line.part_id);
    if (!old) said.push(copy.mgrx.changedAdded(line.name));
    else if (old.qty !== line.qty) {
      said.push(
        copy.mgrx.changedQty(
          line.name,
          formatQty(old.qty, old.unit),
          formatQty(line.qty, line.unit),
        ),
      );
    }
  }
  for (const line of was.values()) {
    if (!now.has(line.part_id)) said.push(copy.mgrx.changedRemoved(line.name));
  }
  return said;
}

// The place a line is drawn from, in words, from the kind the server sent.
export function sourceWords(copy: Copy, line: RequestLine): string {
  if (line.warehouse_kind === "van") return copy.fromVan;
  if (line.warehouse_kind === "depot") return copy.fromDepot;
  if (line.warehouse_kind === "procurement") return copy.fromProcurement;
  return "";
}

// Where a part comes from, in words. A part split over sources says how many from each.
export function partSourceWords(
  copy: Copy,
  portions: RequestLine[],
  qtyText: (qty: number) => string,
): string {
  const [only] = portions;
  if (portions.length === 1 && only) return sourceWords(copy, only);
  return splitWords(portions, qtyText, (portion) => sourceWords(copy, portion));
}

// The note sent with a rejection: the chosen reason and the manager's own words, within the cap.
export const NOTE_MAX = 200;
export function rejectionNote(reason: string | null, words: string): string {
  return [reason, words.trim()].filter(Boolean).join(" · ").slice(0, NOTE_MAX);
}

export interface ReasonGroup {
  key: string;
  text: string;
  evidence: string[];
}

// The server's findings, one line per kind. A part replaced on several earlier jobs is one
// sentence with each job under it, not the same sentence three times.
export function reasonGroups(copy: Copy, item: ApprovalItem, tech: string): ReasonGroup[] {
  const groups = new Map<string, ReasonGroup>();
  for (const reason of item.reasons) {
    const key = reason.code ?? reason.rule;
    const group = groups.get(key) ?? { key, text: managerReason(copy, reason, tech), evidence: [] };
    if (reason.code === "REPEAT_REPAIR" && reason.message) group.evidence.push(reason.message);
    groups.set(key, group);
  }
  return [...groups.values()];
}
