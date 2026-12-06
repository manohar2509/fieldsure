// How a job's detail fields are shown (change request 36). The server writes the fields and the
// SLA due time; this only formats them and says whether the job is late.

export type SlaState = "ok" | "soon" | "late";

const SOON_MS = 60 * 60 * 1000;

export function slaState(dueIso: string | null | undefined, now: number): SlaState | null {
  if (!dueIso) return null;
  const due = Date.parse(dueIso);
  if (Number.isNaN(due)) return null;
  if (due <= now) return "late";
  return due - now <= SOON_MS ? "soon" : "ok";
}

const stamp = (iso: string): string =>
  new Date(iso).toLocaleString([], {
    day: "numeric",
    month: "short",
    hour: "numeric",
    minute: "2-digit",
  });

export const formatStamp = (iso: string | null | undefined): string | null =>
  iso && !Number.isNaN(Date.parse(iso)) ? stamp(iso) : null;

// "8 Dec, 9:30 am to 1:30 pm" when both ends fall on one day, otherwise both stamps in full.
export function formatWindow(from: string | null, to: string | null): string | null {
  if (!from || !to) return formatStamp(from ?? to);
  const a = new Date(from);
  const b = new Date(to);
  if (Number.isNaN(a.getTime()) || Number.isNaN(b.getTime())) return null;
  if (a.toDateString() === b.toDateString()) {
    const time = (d: Date) => d.toLocaleTimeString([], { hour: "numeric", minute: "2-digit" });
    const day = a.toLocaleDateString([], { day: "numeric", month: "short" });
    return `${day}, ${time(a)} – ${time(b)}`;
  }
  return `${stamp(from)} – ${stamp(to)}`;
}

// A phone link keeps digits and the leading plus only.
export const telHref = (phone: string): string => `tel:${phone.replace(/[^\d+]/g, "")}`;

// <input type="datetime-local"> holds local time without a zone.
export function toLocalInput(iso: string | null | undefined): string {
  if (!iso || Number.isNaN(Date.parse(iso))) return "";
  const d = new Date(iso);
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`;
}

export const fromLocalInput = (value: string): string | null =>
  value ? new Date(value).toISOString() : null;
