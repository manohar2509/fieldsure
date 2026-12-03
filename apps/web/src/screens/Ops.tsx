import { useReducer, useRef, useState } from "react";
import { DraftCard } from "../components/DraftCard";
import { JobList } from "../components/JobList";
import { JobPanel } from "../components/JobPanel";
import { OpsTeamPanel } from "../components/OpsTeamPanel";
import { ReceiptPanel } from "../components/ReceiptPanel";
import type { ServiceReport, StressResult } from "../core/api";
import { toDraftModel } from "../core/draftModel";
import { shouldReload } from "../core/liveRefresh";
import { formatRupees } from "../core/money";
import { addRow, toTraceRow } from "../core/trace";
import { useCoreEvents, useDraft, useJobContext, useJobs } from "../hooks";
import { useServices } from "../services";

const STRESS_CASES = [
  { id: "stale_approval", label: "Stale approval" },
  { id: "duplicate_retry", label: "Duplicate retry" },
  { id: "last_unit_race", label: "Last unit race" },
  { id: "fake_approval_claim", label: "Fake approval claim" },
];

export function Ops() {
  const api = useServices()?.api;
  const [tick, bump] = useReducer((n: number) => n + 1, 0);
  const [rows, setRows] = useState<ReturnType<typeof toTraceRow>[]>([]);
  const [stressResult, setStressResult] = useState<StressResult | null>(null);
  const [stressError, setStressError] = useState<string | null>(null);
  const [report, setReport] = useState<ServiceReport | null>(null);
  const nextId = useRef(0);
  const status = useCoreEvents({
    onEvent: (event) => {
      setRows((old) => addRow(old, toTraceRow(nextId.current++, event)));
      if (shouldReload(event)) bump();
    },
    onResync: bump,
  });

  const jobs = useJobs(tick);
  const [chosen, setChosen] = useState<string | null>(null);
  const job = jobs.data?.find((j) => j.work_order_id === chosen) ?? null;
  const context = useJobContext(job?.work_order_id ?? null, tick);
  const draft = useDraft(job?.draft_id, tick);

  return (
    <main className="two-column">
      <section aria-labelledby="timeline-heading">
        <h2 id="timeline-heading">Event timeline</h2>
        <p className="muted" role="status">
          Event stream:{" "}
          {status === "open"
            ? "connected"
            : status === "connecting"
              ? "connecting"
              : "disconnected"}
        </p>
        {rows.length === 0 ? (
          <p className="muted">No events yet.</p>
        ) : (
          <table>
            <thead>
              <tr>
                <th scope="col">Time</th>
                <th scope="col">Event</th>
                <th scope="col">Work order</th>
                <th scope="col">Correlation</th>
                <th scope="col" className="num">
                  Version
                </th>
              </tr>
            </thead>
            <tbody>
              {rows.map((row) => (
                <tr key={row.id}>
                  <td>{row.time}</td>
                  <th scope="row">{row.name}</th>
                  <td>{row.workOrderId}</td>
                  <td>
                    <code>{row.correlationId}</code>
                  </td>
                  <td className="num">{row.version ?? ""}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </section>
      <section aria-labelledby="state-heading">
        <h2 id="state-heading">Job and draft</h2>
        {jobs.error && (
          <p className="error" role="alert">
            {jobs.error}
          </p>
        )}
        {jobs.data && <JobList jobs={jobs.data} selectedId={chosen} onSelect={setChosen} />}
        {context.data && <JobPanel job={context.data} />}
        {draft.data && <DraftCard draft={toDraftModel(draft.data)} />}
        {draft.data?.phase === "COMMITTED" && (
          <ReceiptPanel operationId={`OP-${draft.data.draft_id}`} tick={tick} />
        )}
        {job && api?.getReport && (
          <div className="panel">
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
        )}
        {(api?.runStress || api?.resetDemo) && (
          <section aria-labelledby="stress-heading" className="panel">
            <h3 id="stress-heading">Safety stress checks</h3>
            <div className="actions">
              {api?.resetDemo && (
                <button
                  type="button"
                  onClick={() => {
                    setStressError(null);
                    void api
                      .resetDemo?.()
                      .then(() => bump())
                      .catch((err) => setStressError(String(err)));
                  }}
                >
                  Reset demo
                </button>
              )}
              {api?.runStress &&
                STRESS_CASES.map((item) => (
                  <button
                    key={item.id}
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
                ))}
            </div>
            {stressResult && (
              <p className="muted" role="status">
                Stress {stressResult.scenario}: {stressResult.blocked ? "blocked" : "passed"} (
                {stressResult.code})
              </p>
            )}
            {stressError && (
              <p className="error" role="alert">
                {stressError}
              </p>
            )}
          </section>
        )}
        {api && <OpsTeamPanel api={api} jobs={jobs.data ?? []} onAssigned={bump} />}
      </section>
    </main>
  );
}
