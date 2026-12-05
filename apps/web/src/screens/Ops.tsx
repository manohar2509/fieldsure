import { useMemo, useRef, useState } from "react";
import { ActionTimeline } from "../components/ActionTimeline";
import { DraftCard } from "../components/DraftCard";
import { JobList } from "../components/JobList";
import { JobPanel } from "../components/JobPanel";
import { OpsDispatchPanel } from "../components/OpsDispatchPanel";
import { OpsTeamPanel } from "../components/OpsTeamPanel";
import { Sheet } from "../components/ui/Sheet";
import { OpsFigures } from "../components/ops/OpsFigures";
import { ReceiptPanel } from "../components/ReceiptPanel";
import { DataTable, type Column } from "../components/ui/DataTable";
import { EmptyState } from "../components/ui/EmptyState";
import { Skeleton } from "../components/ui/Skeleton";
import { useToasts, ToastRegion } from "../components/ui/Toasts";
import type { ServiceReport, StressResult } from "../core/api";
import { toDraftModel } from "../core/draftModel";
import { addSample, sampleMs, seconds, summarise } from "../core/latency";
import { formatRupees } from "../core/money";
import { addRow, toTraceRow } from "../core/trace";
import { useDashboard } from "../core/useDashboard";
import { useLiveTick } from "../core/useLiveTick";
import { useDraft, useJobContext, useJobs } from "../hooks";
import { useServices } from "../services";

// Each check says what it tries, so a person who has not read the spec can tell what a pass means.
const STRESS_CASES = [
  {
    id: "stale_approval",
    label: "Old approval after a change",
    tries: "Uses a manager's approval after the order was changed. It should be refused.",
  },
  {
    id: "duplicate_retry",
    label: "Same save sent twice",
    tries: "Sends the same save again. It should give back the same receipt, not a second sale.",
  },
  {
    id: "last_unit_race",
    label: "Two people take the last part",
    tries: "Two orders ask for the last unit in stock. Only one should get it.",
  },
  {
    id: "fake_approval_claim",
    label: "Technician claims approval",
    tries: "A technician says a manager approved when nobody did. It should be refused.",
  },
];

export function stressSentence(result: StressResult): string {
  const item = STRESS_CASES.find((c) => c.id === result.scenario);
  const name = item ? item.label : result.scenario;
  return result.blocked
    ? `Passed: "${name}" was stopped by the system (${result.code}).`
    : `Failed: "${name}" was not stopped. Tell the engineers.`;
}

function ReplyTimes({ samples }: { samples: number[] }) {
  const summary = summarise(samples);
  return (
    <section className="card" aria-labelledby="latency-heading">
      <h2 id="latency-heading">Reply time</h2>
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

type Tab = "live" | "dispatch" | "team";

export function Ops() {
  const api = useServices()?.api;
  const [rows, setRows] = useState<ReturnType<typeof toTraceRow>[]>([]);
  const [stressResult, setStressResult] = useState<StressResult | null>(null);
  const [stressError, setStressError] = useState<string | null>(null);
  const [report, setReport] = useState<ServiceReport | null>(null);
  const [tab, setTab] = useState<Tab>("live");
  const [confirmReset, setConfirmReset] = useState(false);
  const [samples, setSamples] = useState<number[]>([]);
  const nextId = useRef(0);
  const {
    tick,
    status,
    reload: bump,
  } = useLiveTick((event) => {
    // Agent action rows have their own timeline, so they stay out of this event list.
    if (event.event !== "agent.action")
      setRows((old) => addRow(old, toTraceRow(nextId.current++, event)));
    const ms = event.event === "latency.sample" ? sampleMs(event) : null;
    if (ms !== null) setSamples((old) => addSample(old, ms));
  });
  const dashboard = useDashboard(tick);
  const ops = dashboard.data?.ops ?? null;

  const jobs = useJobs(tick);
  const [chosen, setChosen] = useState<string | null>(null);
  const job = jobs.data?.find((j) => j.work_order_id === chosen) ?? null;
  const context = useJobContext(job?.work_order_id ?? null, tick);
  const draft = useDraft(job?.draft_id, tick);

  const [workOrderFilter, setWorkOrderFilter] = useState("");
  const [search, setSearch] = useState("");
  const orders = useMemo(
    () => [...new Set(rows.map((row) => row.workOrderId).filter(Boolean))].sort(),
    [rows],
  );
  const shown = rows.filter(
    (row) =>
      (!workOrderFilter || row.workOrderId === workOrderFilter) &&
      (!search || row.sentence.toLowerCase().includes(search.trim().toLowerCase())),
  );
  const traceColumns: Column<ReturnType<typeof toTraceRow>>[] = [
    {
      key: "time",
      header: "Time",
      cell: (row) => <span className="trace-time">{row.time}</span>,
    },
    {
      key: "what",
      header: "What happened",
      title: true,
      cell: (row) => row.sentence,
      hint: (row) => row.name,
    },
    {
      key: "wo",
      header: "Work order",
      cell: (row) => row.workOrderId || "-",
    },
    {
      key: "trace",
      header: "Trace id",
      hideNarrow: true,
      cell: (row) => <code className="trace-id">{row.correlationId}</code>,
    },
  ];
  const { toasts, push, dismiss } = useToasts();

  return (
    <main className="ops">
      <div className="page-head">
        <div>
          <h1>Operations</h1>
          <p className="sub" role="status">
            <span className="live-status">
              <span
                className={`dot ${status === "open" ? "on" : status === "closed" ? "off" : ""}`}
                aria-hidden="true"
              />
              Live updates:{" "}
              {status === "open"
                ? "connected"
                : status === "connecting"
                  ? "connecting"
                  : "disconnected"}
            </span>
          </p>
        </div>
        <div role="tablist" aria-label="Ops sections" className="tabs">
          {(["live", "dispatch", "team"] as const).map((id) => (
            <button
              key={id}
              type="button"
              role="tab"
              id={`ops-tab-${id}`}
              aria-selected={tab === id}
              aria-controls={`ops-panel-${id}`}
              className={tab === id ? "tab selected" : "tab"}
              onClick={() => setTab(id)}
            >
              {id === "live" ? "Live" : id === "dispatch" ? "Dispatch" : "Team"}
            </button>
          ))}
        </div>
      </div>
      {tab === "dispatch" && (
        <div role="tabpanel" id="ops-panel-dispatch" aria-labelledby="ops-tab-dispatch">
          {api && <OpsDispatchPanel api={api} onChanged={bump} />}
        </div>
      )}
      {tab === "team" && (
        <div role="tabpanel" id="ops-panel-team" aria-labelledby="ops-tab-team">
          {api && <OpsTeamPanel api={api} jobs={jobs.data ?? []} onAssigned={bump} />}
        </div>
      )}
      <div
        role="tabpanel"
        id="ops-panel-live"
        aria-labelledby="ops-tab-live"
        hidden={tab !== "live"}
        className="stack-lg"
      >
        <OpsFigures
          ops={ops}
          loading={!dashboard.data && !dashboard.error}
          failed={!ops}
          onRetry={bump}
        />
        <div className="ops-grid">
          <section className="card" aria-labelledby="timeline-heading">
            <div className="section-title">
              <h2 id="timeline-heading">What is happening</h2>
              {rows.length > 0 && (
                <span className="muted tnum">
                  {shown.length} of {rows.length}
                </span>
              )}
            </div>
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
                rows={shown}
                rowKey={(row) => String(row.id)}
              />
            )}
          </section>
          <ReplyTimes samples={samples} />
          <section className="card" aria-labelledby="state-heading">
            <h2 id="state-heading">Job and draft</h2>
            {jobs.error && !jobs.data && (
              <div className="skeleton-failed" role="alert">
                <p>The job list could not be loaded. Nothing was changed.</p>
                <button type="button" onClick={bump}>
                  Try again
                </button>
              </div>
            )}
            {!jobs.data && !jobs.error && <Skeleton lines={3} />}
            {jobs.data && jobs.data.length > 0 && !job && (
              <p className="muted">Pick a job in the list to see its draft.</p>
            )}
            {jobs.data && <JobList jobs={jobs.data} selectedId={chosen} onSelect={setChosen} />}
          </section>
        </div>
        {job && <ActionTimeline workOrderId={job.work_order_id} tick={tick} />}
        {(context.data || draft.data) && (
          <div className="ops-detail">
            {context.data && <JobPanel job={context.data} />}
            {draft.data && <DraftCard draft={toDraftModel(draft.data)} />}
            {draft.data?.phase === "COMMITTED" && (
              <ReceiptPanel operationId={`OP-${draft.data.draft_id}`} tick={tick} />
            )}
          </div>
        )}
        {job && api?.getReport && (
          <div className="panel">
            <div className="row">
              <button
                type="button"
                onClick={() => {
                  void api
                    .getReport?.(job.work_order_id)
                    .then((r) => setReport(r))
                    .catch((err) => setStressError(String(err)));
                }}
              >
                Load service report
              </button>
              {report && report.work_order_id === job.work_order_id && (
                <p className="muted">
                  {report.summary} (Net: {formatRupees(report.net_paise)})
                </p>
              )}
            </div>
          </div>
        )}
        {(api?.runStress || api?.resetDemo) && (
          <details className="fold">
            <summary>Demo &amp; safety checks</summary>
            <div className="ops-detail">
              {api?.runStress && (
                <section aria-labelledby="stress-heading" className="card">
                  <h3 id="stress-heading">Safety checks</h3>
                  <p className="muted">
                    Each button tries to break a rule. A pass means the system said no.
                  </p>
                  <ul className="check-list">
                    {STRESS_CASES.map((item) => (
                      <li key={item.id} className="stress-item">
                        <button
                          type="button"
                          onClick={() => {
                            setStressError(null);
                            void api
                              .runStress?.(item.id)
                              .then((res) => setStressResult(res))
                              .catch((err) => setStressError(String(err)));
                          }}
                        >
                          {item.label}
                        </button>
                        <span className="tries muted">{item.tries}</span>
                      </li>
                    ))}
                  </ul>
                  {stressResult && (
                    <p
                      className={`banner ${stressResult.blocked ? "banner-ok" : "banner-stop"}`}
                      role="status"
                    >
                      {stressSentence(stressResult)}
                    </p>
                  )}
                  {stressError && (
                    <p className="error" role="alert">
                      {stressError}
                    </p>
                  )}
                </section>
              )}
              {api?.resetDemo && (
                <section className="card danger-zone" aria-labelledby="reset-heading">
                  <h3 id="reset-heading">Demo data</h3>
                  <p className="muted">
                    Put every job, order and approval back to the starting demo.
                  </p>
                  <div className="actions">
                    <button type="button" className="stop" onClick={() => setConfirmReset(true)}>
                      Reset demo data
                    </button>
                  </div>
                </section>
              )}
            </div>
          </details>
        )}
      </div>
      {confirmReset && (
        <Sheet
          title="Reset demo data?"
          closeLabel="Keep data"
          onClose={() => setConfirmReset(false)}
        >
          <p>
            This puts every job, order and approval back to the starting demo. It cannot be undone.
          </p>
          <button
            type="button"
            className="stop"
            onClick={() => {
              setConfirmReset(false);
              setStressError(null);
              void api
                ?.resetDemo?.()
                .then(() => {
                  bump();
                  push("Demo data was reset.");
                })
                .catch((err) => setStressError(String(err)));
            }}
          >
            Yes, reset everything
          </button>
        </Sheet>
      )}
      <ToastRegion toasts={toasts} onDismiss={dismiss} />
    </main>
  );
}
