// Why a draft needs the manager, in fixed wording for the technician and for the manager. The
// words come from server finding codes. Text written by the model is never shown to the
// technician; the manager sees the server's own rule message only when the code is not known.

import type { Copy } from "./copy";

export const TECH_REASON_CODES = [
  "REPEAT_REPAIR",
  "TECH_CAP_EXCEEDED",
  "CLIENT_CAP_EXCEEDED",
  "NOT_COVERED",
];

export function techReason(copy: Copy, code: string): string | null {
  switch (code) {
    case "REPEAT_REPAIR":
      return copy.reasonRepeat;
    case "TECH_CAP_EXCEEDED":
      return copy.reasonTechCap;
    case "CLIENT_CAP_EXCEEDED":
      return copy.reasonClientCap;
    case "NOT_COVERED":
      return copy.reasonCoverage;
    default:
      return null;
  }
}

export function managerReason(
  copy: Copy,
  reason: { code?: string | null; message: string },
  tech: string,
): string {
  switch (reason.code) {
    case "REPEAT_REPAIR":
      return copy.mgrRepeat;
    case "TECH_CAP_EXCEEDED":
      return copy.mgrOverTech(tech);
    case "CLIENT_CAP_EXCEEDED":
      return copy.mgrOverClient;
    case "NOT_COVERED":
      return copy.mgrCoverage;
    default:
      return reason.message;
  }
}

// Whether the server's rule findings ask for a manager, with the reasons in plain words. A manager
// is needed only for R05 (coverage), R06 (repeat repair) and R08 (over the technician's limit);
// the server decides and these are its codes. `reasons` is empty when none is needed.
export function approvalNeed(
  copy: Copy,
  warnCodes: readonly string[],
): { needed: boolean; reasons: string[] } {
  const reasons = [...new Set(warnCodes.flatMap((code) => techReason(copy, code) ?? []))];
  return { needed: warnCodes.length > 0, reasons };
}
