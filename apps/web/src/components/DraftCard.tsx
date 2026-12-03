import type { DraftModel } from "../core/draftModel";

export function DraftCard({ draft }: { draft: DraftModel }) {
  return (
    <section className="card" aria-labelledby={`draft-${draft.draftId}`}>
      <header className="card-head">
        <h3 id={`draft-${draft.draftId}`}>
          {draft.kind === "cancel" ? "Cancellation" : "Draft"} for {draft.workOrderId}
        </h3>
        <span className={draft.blocking ? "chip chip-warn" : "chip"}>{draft.phaseLabel}</span>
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
        <table>
          <caption className="visually-hidden">Parts on the draft</caption>
          <thead>
            <tr>
              <th scope="col">Part</th>
              <th scope="col" className="num">
                Qty
              </th>
              <th scope="col">Coverage</th>
              <th scope="col" className="num">
                Customer pays
              </th>
            </tr>
          </thead>
          <tbody>
            {draft.lines.map((line) => (
              <tr key={line.partId}>
                <th scope="row">
                  {line.name}
                  <small className="muted part-detail">
                    {line.partId}
                    {line.source ? ` · ${line.source}` : ""}
                  </small>
                </th>
                <td className="num">
                  {line.qty} {line.unit}
                </td>
                <td>{line.coverage}</td>
                <td className="num">{line.amount}</td>
              </tr>
            ))}
          </tbody>
          <tfoot>
            <tr>
              <th scope="row" colSpan={3}>
                {draft.kind === "cancel" ? "Authorisation value released" : "Customer total"}
              </th>
              <td className="num">{draft.total}</td>
            </tr>
          </tfoot>
        </table>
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
