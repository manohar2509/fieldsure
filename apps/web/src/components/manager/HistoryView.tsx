import { useState } from "react";
import type { PendingApprovals } from "../../core/api";
import type { Copy } from "../../core/copy";
import {
  ageLabel,
  clockTime,
  type ManagerDashboard,
  type RepeatRepair,
} from "../../core/dashboard";
import { formatRupeesShort } from "../../core/money";
import { DashError, Widget } from "../dash/StatTile";
import { Chip } from "../ui/Chip";
import { DataTable, type Column } from "../ui/DataTable";
import { Skeleton } from "../ui/Skeleton";

type Filter = "all" | "approved" | "rejected" | "customer";
type Row = ManagerDashboard["history"][number];
type Cancellation = NonNullable<PendingApprovals["cancellations"]>[number];

// What was decided, with the figures that go with it: median time, decisions, what was authorised
// against the limit, repeat repairs to watch, and the customers who said no. Everything here is
// read from the dashboard and the pending list; nothing is computed except the count in a filter.
export function HistoryView({
  mgr,
  loading,
  failed,
  cancellations,
  copy,
  onRetry,
}: {
  mgr: ManagerDashboard | null;
  loading: boolean;
  failed: boolean;
  cancellations: Cancellation[];
  copy: Copy;
  onRetry(): void;
}) {
  const [filter, setFilter] = useState<Filter>("all");
  const rows: Row[] = (mgr?.history ?? []).filter((row) =>
    filter === "approved"
      ? row.decision === "approved" && !row.superseded
      : filter === "rejected"
        ? row.decision === "rejected" && !row.superseded
        : true,
  );
  const historyColumns: Column<Row>[] = [
    {
      key: "job",
      header: copy.dash.colJob,
      title: true,
      cell: (row) => (
        <>
          {row.work_order_id}
          <small className="muted"> · {row.technician_name}</small>
        </>
      ),
    },
    {
      key: "decision",
      header: copy.dash.colDecision,
      cell: (row) => (
        <Chip tone={row.superseded ? "neutral" : row.decision === "approved" ? "ok" : "stop"}>
          {row.superseded
            ? copy.dash.superseded
            : row.decision === "approved"
              ? copy.dash.approved
              : copy.dash.rejected}
        </Chip>
      ),
    },
    {
      key: "amount",
      header: "₹",
      align: "end",
      cell: (row) => <span className="tnum">{formatRupeesShort(row.total_paise)}</span>,
    },
    { key: "note", header: copy.dash.colNote, hideNarrow: true, cell: (row) => row.note || "-" },
    {
      key: "wait",
      header: copy.dash.colWait,
      align: "end",
      cell: (row) => ageLabel(row.wait_seconds),
    },
    {
      key: "at",
      header: copy.mgrx.colWhen,
      hideNarrow: true,
      cell: (row) => clockTime(row.decided_at),
    },
  ];
  const cancelColumns: Column<Cancellation>[] = [
    {
      key: "job",
      header: copy.dash.colJob,
      title: true,
      cell: (row) => (
        <>
          {row.work_order_id}
          <small className="muted"> · {row.serial_no}</small>
        </>
      ),
    },
    { key: "client", header: copy.mgrx.colClient, cell: (row) => row.client_name },
    {
      key: "released",
      header: copy.mgrx.colReleased,
      align: "end",
      cell: (row) => <span className="tnum">{formatRupeesShort(row.released_paise)}</span>,
    },
    {
      key: "now",
      header: copy.mgrx.colRemaining,
      align: "end",
      cell: (row) => <span className="tnum">{formatRupeesShort(row.remaining_total_paise)}</span>,
    },
    {
      key: "when",
      header: copy.mgrx.colWhen,
      hideNarrow: true,
      cell: (row) => clockTime(row.committed_at),
    },
  ];
  const repeatColumns: Column<RepeatRepair>[] = [
    {
      key: "unit",
      header: copy.dash.colUnit,
      title: true,
      cell: (repeat) => (
        <>
          {repeat.serial_no}
          <small className="muted"> · {repeat.client_name}</small>
        </>
      ),
    },
    { key: "part", header: copy.dash.colPart, cell: (repeat) => repeat.part_name },
    {
      key: "times",
      header: copy.dash.colTimes,
      align: "end",
      cell: (repeat) => <span className="tnum">{repeat.times}</span>,
    },
    {
      key: "last",
      header: copy.dash.colLast,
      cell: (repeat) =>
        `${copy.dash.daysAgo(repeat.days_since_last)} · ${repeat.last_work_order_id}`,
    },
  ];
  const filters: { id: Filter; label: string }[] = [
    { id: "all", label: copy.mgrx.filterAllRows },
    { id: "approved", label: copy.mgrx.filterApproved },
    { id: "rejected", label: copy.mgrx.filterRejected },
    { id: "customer", label: copy.mgrx.filterCustomer(cancellations.length) },
  ];
  return (
    <main className="manager mgr-page">
      <div className="page-head">
        <div>
          <h1>{copy.mgrx.tabHistory}</h1>
          <p className="sub">{copy.mgrx.historySub}</p>
        </div>
      </div>
      {loading && <Skeleton lines={3} onRetry={onRetry} failedText={copy.ui.skeletonFailed} />}
      {failed && <DashError copy={copy} onRetry={onRetry} />}
      {mgr && (
        <>
          <dl className="mgr-figures">
            <div>
              <dt>{copy.mgrx.figMedian}</dt>
              <dd className="tnum">
                {mgr.median_decide_seconds_7d === null
                  ? copy.dash.notAvailable
                  : ageLabel(mgr.median_decide_seconds_7d)}
              </dd>
            </div>
            <div>
              <dt>{copy.mgrx.figDecisions}</dt>
              <dd className="tnum">{mgr.decisions_7d}</dd>
            </div>
            <div>
              <dt>
                {mgr.limit_paise === null
                  ? copy.dash.authorised7
                  : copy.mgrx.figAuthorised(formatRupeesShort(mgr.limit_paise))}
              </dt>
              <dd className="tnum">{formatRupeesShort(mgr.authorised_7d_paise)}</dd>
            </div>
            <div>
              <dt>{copy.mgrx.figRepeats}</dt>
              <dd className="tnum">{mgr.repeats.length}</dd>
            </div>
          </dl>
          <div className="mgr-history-grid">
            <section className="stack" aria-label={copy.dash.history}>
              <div className="mgr-filters" role="group" aria-label={copy.dash.history}>
                {filters.map((item) => (
                  <button
                    key={item.id}
                    type="button"
                    aria-pressed={filter === item.id}
                    className={`mgr-filter-button${filter === item.id ? " on" : ""}`}
                    onClick={() => setFilter(item.id)}
                  >
                    {item.label}
                  </button>
                ))}
              </div>
              {filter === "customer" ? (
                cancellations.length === 0 ? (
                  <p className="muted">{copy.mgrx.noRows}</p>
                ) : (
                  <DataTable
                    caption={copy.mgrx.filterCustomer(cancellations.length)}
                    columns={cancelColumns}
                    rows={cancellations}
                    rowKey={(row) => row.operation_id}
                  />
                )
              ) : rows.length === 0 ? (
                <p className="muted">
                  {mgr.history.length === 0 ? copy.dash.historyNone : copy.mgrx.noRows}
                </p>
              ) : (
                <DataTable
                  caption={copy.dash.history}
                  columns={historyColumns}
                  rows={rows}
                  rowKey={(row) => `${row.draft_id}:${row.decided_at}`}
                />
              )}
            </section>
            <Widget id="repeats-heading" title={copy.dash.repeats}>
              {mgr.repeats.length === 0 ? (
                <p className="muted">{copy.dash.repeatsNone}</p>
              ) : (
                <DataTable
                  caption={copy.dash.repeats}
                  columns={repeatColumns}
                  rows={mgr.repeats}
                  rowKey={(repeat) => `${repeat.serial_no}:${repeat.part_id}`}
                />
              )}
            </Widget>
          </div>
        </>
      )}
    </main>
  );
}
