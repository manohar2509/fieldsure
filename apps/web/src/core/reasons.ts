// Why a draft needs the manager, in fixed wording for the technician and for the manager. The
// words come from server finding codes. Text written by the model is never shown to the
// technician; the manager sees the server's own rule message only when the code is not known.

import type { Copy } from "./copy";

export const TECH_REASON_CODES = ["REPEAT_REPAIR", "TECH_CAP_EXCEEDED", "CLIENT_CAP_EXCEEDED"];

export function techReason(copy: Copy, code: string): string | null {
  switch (code) {
    case "REPEAT_REPAIR":
      return copy.reasonRepeat;
    case "TECH_CAP_EXCEEDED":
      return copy.reasonTechCap;
    case "CLIENT_CAP_EXCEEDED":
      return copy.reasonClientCap;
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
    default:
      return reason.message;
  }
}
