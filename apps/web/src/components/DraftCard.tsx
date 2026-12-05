import type { DraftModel, LineRow } from "../core/draftModel";
import { Chip } from "./ui/Chip";
import { DataTable, type Column } from "./ui/DataTable";

const COLUMNS: Column<LineRow>[] = [
  {
    key: "part",
    header: "Part",
    title: true,
    cell: (line) => (
      <>
        {line.name}
        <small className="muted part-detail">
          {line.partId}
          {line.source ? ` · ${line.source}` : ""}
        </small>
      </>
    ),
  },
  {
    key: "qty",
    header: "Qty",
    align: "end",
    cell: (line) => (
      <span className="tnum">
        {line.qty} {line.unit}
      </span>
    ),
  },
  { key: "coverage", header: "Coverage", cell: (line) => line.coverage },
  {
    key: "amount",
    header: "Customer pays",
    align: "end",
    cell: (line) => <span className="money">{line.amount}</span>,
  },
];

export function DraftCard({ draft }: { draft: DraftModel }) {
  return (
    <section
      className="card stack"
      data-never-fade="true"
      aria-labelledby={`draft-${draft.draftId}`}
    >
      <header className="card-head">
        <h3 id={`draft-${draft.draftId}`}>
          {draft.kind === "cancel" ? "Cancellation" : "Draft"} for {draft.workOrderId}
        </h3>
        <Chip tone={draft.blocking ? "warn" : "neutral"}>{draft.phaseLabel}</Chip>
      </header>
      {draft.kind === "cancel" && (
        <p>
          {draft.phase === "COMMITTED"
            ? "Customer-declined quantities were removed from the authorised scope."
            : "Customer declined these quantities. Nothing is released until you confirm."}
        </p>
      )}
      {draft.blocking && (
        <p className="banner" role="status">
          Manager review pending. Nothing is committed until the manager decides.
        </p>
      )}
      {draft.lines.length === 0 ? (
        <p className="muted">No parts on this draft yet.</p>
      ) : (
        <DataTable
          caption="Parts on the draft"
          columns={COLUMNS}
          rows={draft.lines}
          rowKey={(line) => line.partId}
          footer={{
            label: draft.kind === "cancel" ? "Authorisation value released" : "Customer total",
            value: <span className="money">{draft.total}</span>,
          }}
        />
      )}
      {draft.kind === "cancel" && draft.remainingTotal !== null && (
        <p>
          Remaining customer estimate: <strong>{draft.remainingTotal}</strong>
        </p>
      )}
      <p className="muted">
        Version {draft.version} · hash <code>{draft.shortHash}</code>
      </p>
      {draft.notes && <p>{draft.notes}</p>}
    </section>
  );
}
