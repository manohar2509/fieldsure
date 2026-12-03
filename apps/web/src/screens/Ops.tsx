import { useReducer, useRef, useState } from "react";
import { DraftCard } from "../components/DraftCard";
import { JobList } from "../components/JobList";
import { JobPanel } from "../components/JobPanel";
import { OpsTeamPanel } from "../components/OpsTeamPanel";
import { Sheet } from "../components/tech/Sheet";
import { ReceiptPanel } from "../components/ReceiptPanel";
import type { ServiceReport, StressResult } from "../core/api";
import { toDraftModel } from "../core/draftModel";
import { shouldReload } from "../core/liveRefresh";
import { formatRupees } from "../core/money";
import { addRow, toTraceRow } from "../core/trace";
import { useCoreEvents, useDraft, useJobContext, useJobs } from "../hooks";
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

type Tab = "live" | "team";

export function Ops() {
  const api = useServices()?.api;
  const [tick, bump] = useReducer((n: number) => n + 1, 0);
  const [rows, setRows] = useState<ReturnType<typeof toTraceRow>[]>([]);
  const [stressResult, setStressResult] = useState<StressResult | null>(null);
  const [stressError, setStressError] = useState<string | null>(null);
  const [report, setReport] = useState<ServiceReport | null>(null);
  const [tab, setTab] = useState<Tab>("live");
  const [confirmReset, setConfirmReset] = useState(false);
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
    <main className="ops">
      <div role="tablist" aria-label="Ops sections" className="tabs">
        {(["live", "team"] as const).map((id) => (
          <button
            key={id}
            type="button"
            role="tab"
            id={`ops-tab-${id}`}
            aria-selected={tab === id}
            aria-controls={`ops-panel-${id}`}
            className={tab === id ? "tab selected" : "tab secondary"}
            onClick={() => setTab(id)}
          >
            {id === "live" ? "Live" : "Team"}
          </button>
        ))}
      </div>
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
        className="two-column"
      >
        <section aria-labelledby="timeline-heading">
          <h2 id="timeline-heading">What is happening</h2>
          <p className="muted" role="status">
            Live updates:{" "}
            {status === "open"
              ? "connected"
              : status === "connecting"
                ? "connecting"
                : "disconnected"}
          </p>
          {rows.length === 0 ? (
            <p className="muted">Nothing has happened yet.</p>
          ) : (
            <table>
              <thead>
                <tr>
                  <th scope="col">Time</th>
                  <th scope="col">What happened</th>
                  <th scope="col">Work order</th>
                  <th scope="col">Trace id</th>
                </tr>
              </thead>
              <tbody>
                {rows.map((row) => (
                  <tr key={row.id}>
                    <td>{row.time}</td>
                    <th scope="row" title={row.name}>
                      {row.sentence}
                    </th>
                    <td>{row.workOrderId}</td>
                    <td>
                      <code>{row.correlationId}</code>
                    </td>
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
              <h3 id="stress-heading">Safety checks</h3>
              <p className="muted">
                Each button tries to break a rule. A pass means the system said no.
              </p>
              {api?.runStress &&
                STRESS_CASES.map((item) => (
                  <div key={item.id} className="stress-item">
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
                    <span className="muted">{item.tries}</span>
                  </div>
                ))}
              {stressResult && (
                <p className="muted" role="status">
                  {stressSentence(stressResult)}
                </p>
              )}
              {stressError && (
                <p className="error" role="alert">
                  {stressError}
                </p>
              )}
              {api?.resetDemo && (
                <div className="actions">
                  <button type="button" className="secondary" onClick={() => setConfirmReset(true)}>
                    Reset demo data
                  </button>
                </div>
              )}
            </section>
          )}
        </section>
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
                .then(() => bump())
                .catch((err) => setStressError(String(err)));
            }}
          >
            Yes, reset everything
          </button>
        </Sheet>
      )}
    </main>
  );
}
