// What the Ops screens decide from figures the server already sent. No money is computed here.

import type { DispatchWorkOrder, ErpDelivery } from "./api";
import { copyFor, type Copy } from "./copy";
import { ageLabel, type OpsDashboard } from "./dashboard";

export type AttentionTone = "stop" | "warn";

export interface AttentionItem {
  key: "erp" | "erp-stuck" | "waiting" | "stock" | "pool";
  tone: AttentionTone;
  title: string;
  detail: string;
  // Where the person goes next. `jobs` is another screen, the rest scroll to a card on Overview.
  action: { label: string; to: "jobs" | "sync" | "watch" | { job: string } } | null;
}

export const WAITING_LATE_SECONDS = 900;

// Ranked: a failed update to the office system, a manager who has not answered, stock that is out,
// work nobody has claimed. An empty list means nothing needs the person.
export function attentionItems(
  ops: OpsDashboard,
  deliveries: ErpDelivery[] = [],
  words: Copy["erpDelivery"] = copyFor("en").erpDelivery,
): AttentionItem[] {
  const items: AttentionItem[] = [];
  const jobAction = (row: ErpDelivery | undefined): AttentionItem["action"] =>
    row ? { label: words.openJob, to: { job: row.work_order_id } } : null;
  if (ops.erp_failed > 0) {
    const first = deliveries.find((row) => row.status === "FAILED");
    items.push({
      key: "erp",
      tone: "stop",
      title: words.failedTitle(ops.erp_failed),
      detail: first
        ? words.failedDetail(first.work_order_id, first.last_error ?? words.noReason)
        : words.seeList,
      action: jobAction(first),
    });
  }
  if (ops.erp_stuck > 0) {
    const first = deliveries.find((row) => row.status === "PENDING");
    items.push({
      key: "erp-stuck",
      tone: "warn",
      title: words.stuckTitle(ops.erp_stuck),
      detail: first ? words.stuckDetail(first.work_order_id) : words.seeList,
      action: jobAction(first),
    });
  }
  const waiting = ops.waiting_on_manager;
  if (waiting.count > 0 && (waiting.oldest_seconds ?? 0) > WAITING_LATE_SECONDS) {
    items.push({
      key: "waiting",
      tone: "warn",
      title:
        waiting.count === 1
          ? "1 request has waited over 15 minutes for a manager"
          : `${waiting.count} requests are waiting for a manager, the oldest ${ageLabel(waiting.oldest_seconds)}`,
      detail: "A manager has to decide. Ops cannot approve.",
      action: null,
    });
  }
  const out = ops.stock_risk.filter((row) => row.status === "out");
  if (out.length > 0) {
    const names = out.slice(0, 2).map((row) => `${row.part_name} at ${row.warehouse_name}`);
    const more = out.length - names.length;
    items.push({
      key: "stock",
      tone: "warn",
      title: out.length === 1 ? "1 part is out of stock" : `${out.length} parts are out of stock`,
      detail: `${names.join(", ")}${more > 0 ? ` and ${more} more` : ""}.`,
      action: { label: "See stock", to: "watch" },
    });
  }
  if (ops.pool.count > 0) {
    items.push({
      key: "pool",
      tone: "warn",
      title:
        ops.pool.count === 1
          ? "1 job nobody has claimed"
          : `${ops.pool.count} jobs nobody has claimed`,
      detail: `The oldest has waited ${ageLabel(ops.pool.oldest_seconds)}.`,
      action: { label: "Assign jobs", to: "jobs" },
    });
  }
  return items;
}

export const STATUS_WORD: Record<string, string> = {
  open: "Open",
  authorised: "Authorised",
  completion_review: "Completion review",
  completed: "Completed",
  cancelled: "Cancelled",
};

export const statusWord = (status: string): string =>
  STATUS_WORD[status] ?? status.replaceAll("_", " ");

export const isClosed = (job: DispatchWorkOrder) =>
  job.status === "completed" || job.status === "cancelled";

export const isPool = (job: DispatchWorkOrder) => !job.assigned_to && job.status === "open";

export type JobFilter = "active" | "closed" | "all";

export interface JobQuery {
  filter: JobFilter;
  technician: string;
  client: string;
  text: string;
}

// The assigned jobs table. Open pool jobs have their own card above it, so they are not repeated.
export function filterJobs(jobs: DispatchWorkOrder[], query: JobQuery): DispatchWorkOrder[] {
  const needle = query.text.trim().toLowerCase();
  return jobs.filter((job) => {
    if (isPool(job)) return false;
    if (query.filter === "active" && isClosed(job)) return false;
    if (query.filter === "closed" && !isClosed(job)) return false;
    if (query.technician && job.assigned_to !== query.technician) return false;
    if (query.client && job.client_id !== query.client) return false;
    if (!needle) return true;
    return [job.work_order_id, job.serial_no, job.client_name, job.assigned_to_name ?? ""].some(
      (field) => field.toLowerCase().includes(needle),
    );
  });
}

export const PAGE_SIZE = 25;

export interface Page<T> {
  rows: T[];
  page: number;
  pages: number;
  from: number;
  to: number;
  total: number;
}

// `page` is 1 based and is held inside the real range, so a filter that shortens the list never
// leaves the person on a page that is not there.
export function paginate<T>(rows: T[], page: number, size = PAGE_SIZE): Page<T> {
  const pages = Math.max(1, Math.ceil(rows.length / size));
  const at = Math.min(Math.max(1, page), pages);
  const start = (at - 1) * size;
  return {
    rows: rows.slice(start, start + size),
    page: at,
    pages,
    from: rows.length === 0 ? 0 : start + 1,
    to: Math.min(rows.length, start + size),
    total: rows.length,
  };
}

export const PRIORITY_WORD: Record<DispatchWorkOrder["priority"], string> = {
  low: "Low",
  normal: "Normal",
  high: "High",
  urgent: "Urgent",
};
