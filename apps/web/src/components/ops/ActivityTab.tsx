import { useMemo, useState } from "react";
import type { Api } from "../../core/api";
import { seconds, summarise } from "../../core/latency";
import type { TraceRow } from "../../core/trace";
import { DataTable, type Column } from "../ui/DataTable";
import { EmptyState } from "../ui/EmptyState";
import { DemoTools } from "./DemoTools";

function ReplyTimes({ samples }: { samples: number[] }) {
  const summary = summarise(samples);
  return (
    <section className="card" aria-labelledby="latency-heading">
      <div className="section-title">
        <h2 id="latency-heading">Reply time</h2>
      </div>
      <p className="muted">
        From the end of the technician&apos;s speech to the first agent audio. Since this page was
        opened.
      </p>
      {summary ? (
        <dl className="stat-row">
          <div>
            <dt>Last</dt>
            <dd>{seconds(summary.last)}</dd>
          </div>
          <div>
            <dt>Median</dt>
            <dd>{seconds(summary.median)}</dd>
          </div>
          <div>
            <dt>Slowest 1 in 10</dt>
            <dd>{seconds(summary.p90)}</dd>
          </div>
          <div>
            <dt>Replies</dt>
            <dd>{summary.count}</dd>
          </div>
        </dl>
      ) : (
        <p className="muted">No replies measured yet.</p>
      )}
    </section>
  );
}

const traceColumns: Column<TraceRow>[] = [
  { key: "time", header: "Time", cell: (row) => <span className="trace-time">{row.time}</span> },
  {
    key: "what",
    header: "What happened",
    title: true,
    cell: (row) => row.sentence,
    hint: (row) => row.name,
  },
  { key: "wo", header: "Work order", cell: (row) => row.workOrderId || "-" },
  {
    key: "trace",
    header: "Trace id",
    hideNarrow: true,
    cell: (row) => <code className="trace-id">{row.correlationId}</code>,
  },
];

export function ActivityTab({
  rows,
  samples,
  api,
  historyFailed,
  onReset,
}: {
  rows: TraceRow[];
  samples: number[];
  api: Api | undefined;
  historyFailed: boolean;
  onReset(): void;
}) {
  const [workOrderFilter, setWorkOrderFilter] = useState("");
  const [search, setSearch] = useState("");
  const [visible, setVisible] = useState(25);
  const orders = useMemo(
    () => [...new Set(rows.map((row) => row.workOrderId).filter(Boolean))].sort(),
    [rows],
  );
  const shown = rows.filter(
    (row) =>
      (!workOrderFilter || row.workOrderId === workOrderFilter) &&
      (!search || row.sentence.toLowerCase().includes(search.trim().toLowerCase())),
  );
  return (
    <div className="stack-lg">
      <section className="card" aria-labelledby="timeline-heading">
        <div className="section-title">
          <h2 id="timeline-heading">What is happening</h2>
          {rows.length > 0 && (
            <span className="muted tnum">
              {shown.length} of {rows.length}
            </span>
          )}
        </div>
        <p className="muted">
          {historyFailed
            ? "The earlier decisions could not be loaded. This list shows events from when you opened this page."
            : "The latest decisions, then everything that happens while this page is open."}
        </p>
        {rows.length > 0 && (
          <div className="filter-bar">
            <select
              aria-label="Work order"
              value={workOrderFilter}
              onChange={(event) => setWorkOrderFilter(event.target.value)}
            >
              <option value="">All work orders</option>
              {orders.map((id) => (
                <option key={id} value={id}>
                  {id}
                </option>
              ))}
            </select>
            <input
              type="search"
              aria-label="Search events"
              placeholder="Search events"
              value={search}
              onChange={(event) => setSearch(event.target.value)}
            />
          </div>
        )}
        {rows.length === 0 ? (
          <EmptyState icon="pulse" title="Nothing has happened yet.">
            Events appear here as technicians and managers work.
          </EmptyState>
        ) : shown.length === 0 ? (
          <p className="muted">No events match this filter.</p>
        ) : (
          <DataTable
            caption="Events"
            columns={traceColumns}
            rows={shown.slice(0, visible)}
            rowKey={(row) => String(row.id)}
          />
        )}
        {shown.length > visible && (
          <div className="show-more">
            <button type="button" onClick={() => setVisible((n) => n + 25)}>
              Show 25 more
            </button>
          </div>
        )}
      </section>
      <ReplyTimes samples={samples} />
      {api && <DemoTools api={api} onReset={onReset} />}
    </div>
  );
}
