import { useReducer, useRef, useState } from "react";
import { DraftCard } from "../components/DraftCard";
import { JobList } from "../components/JobList";
import { JobPanel } from "../components/JobPanel";
import { ReceiptPanel } from "../components/ReceiptPanel";
import { toDraftModel } from "../core/draftModel";
import { shouldReload } from "../core/liveRefresh";
import { addRow, toTraceRow } from "../core/trace";
import { useCoreEvents, useDraft, useJobContext, useJobs } from "../hooks";

export function Ops() {
  const [tick, bump] = useReducer((n: number) => n + 1, 0);
  const [rows, setRows] = useState<ReturnType<typeof toTraceRow>[]>([]);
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
      </section>
    </main>
  );
}
