import { useReducer, useState } from "react";
import type { ApprovalItem } from "../core/api";
import { ApiError } from "../core/api";
import { formatRupees } from "../core/money";
import { shortHash } from "../core/draftModel";
import { useReloadTick, useResource } from "../hooks";
import { useServices } from "../services";

const identity = (item: ApprovalItem) => `${item.draft_id}:${item.version}:${item.canonical_hash}`;

export function Manager() {
  const services = useServices();
  const { tick, status } = useReloadTick();
  const [refresh, reload] = useReducer((n: number) => n + 1, 0);
  const approvals = useResource(
    services ? "approvals" : null,
    () => services!.api.listApprovals(),
    tick + refresh,
  );
  const [selected, setSelected] = useState<ApprovalItem | null>(null);
  const current =
    selected && approvals.data?.items.find((item) => identity(item) === identity(selected));
  const item = current ?? selected;

  return (
    <main className="two-column">
      <section>
        <h2>Manager review</h2>
        <p className="muted">Approval applies to the exact version and charge shown here.</p>
        {status !== "open" && (
          <p role="status">Live updates are reconnecting. Refresh before deciding.</p>
        )}
        <button type="button" onClick={reload}>
          Refresh requests
        </button>
        {approvals.error && (
          <p className="error" role="alert">
            {approvals.error}
          </p>
        )}
        {approvals.data?.items.length === 0 && <p>No approvals waiting.</p>}
        {(approvals.data?.cancellations?.length ?? 0) > 0 && (
          <section aria-labelledby="cancellation-fyi-heading">
            <h3 id="cancellation-fyi-heading">Cancellation updates</h3>
            <p className="muted">Customer-declined reductions. No approval is needed.</p>
            {approvals.data?.cancellations?.map((update) => (
              <article className="card" key={update.operation_id}>
                <h4>
                  {update.work_order_id} · {update.client_name}
                </h4>
                <p>{update.serial_no} · Customer declined unused scope.</p>
                <dl className="facts">
                  <dt>Authorisation value released</dt>
                  <dd>{formatRupees(update.released_paise)}</dd>
                  <dt>Remaining customer estimate</dt>
                  <dd>{formatRupees(update.remaining_total_paise)}</dd>
                  <dt>Compensation receipt</dt>
                  <dd>
                    <code>{update.operation_id}</code>
                  </dd>
                  <dt>Original authorisation</dt>
                  <dd>
                    <code>{update.original_operation_id}</code>
                  </dd>
                </dl>
                <p className="muted">Saved {new Date(update.committed_at).toLocaleString()}</p>
              </article>
            ))}
          </section>
        )}
        <ul className="job-list">
          {approvals.data?.items.map((request) => (
            <li key={identity(request)}>
              <button
                type="button"
                className="job"
                aria-current={
                  selected && identity(selected) === identity(request) ? "true" : undefined
                }
                onClick={() => setSelected(request)}
              >
                <strong>
                  {request.work_order_id} · {request.client_name}
                </strong>
                <span>
                  Version {request.version} · {formatRupees(request.total_paise)}
                </span>
                <span className="muted">
                  {request.reasons.map((reason) => reason.message).join("; ")}
                </span>
              </button>
            </li>
          ))}
        </ul>
      </section>
      <section>
        {item ? (
          <ApprovalCard
            key={identity(item)}
            item={item}
            active={!!current && !approvals.error && status === "open"}
            onDecision={reload}
          />
        ) : (
          <p className="muted">Select a request to review its parts, stock source and limits.</p>
        )}
      </section>
    </main>
  );
}

function ApprovalCard({
  item,
  active,
  onDecision,
}: {
  item: ApprovalItem;
  active: boolean;
  onDecision: () => void;
}) {
  const services = useServices();
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [decided, setDecided] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [stale, setStale] = useState(false);
  const disabled = !active || busy || decided !== null || stale;

  async function decide(decision: "approved" | "rejected") {
    if (!services || disabled) return;
    setBusy(true);
    setError(null);
    try {
      await services.api.decideApproval(item.draft_id, {
        version: item.version,
        hash: item.canonical_hash,
        decision,
        note: note.trim() || undefined,
      });
      setDecided(decision === "approved" ? "Approved" : "Rejected");
      onDecision();
    } catch (cause) {
      if (
        cause instanceof ApiError &&
        ["STALE_VERSION", "APPROVAL_MISMATCH", "ILLEGAL_STATE"].includes(cause.code ?? "")
      ) {
        setStale(true);
        setError(
          "This request changed or was already decided. Review the current request before deciding.",
        );
        onDecision();
      } else setError(cause instanceof Error ? cause.message : "Could not save the decision.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <section
      className={`card ${!active || stale ? "superseded" : ""}`}
      aria-labelledby="approval-heading"
    >
      <h3 id="approval-heading">Review {item.work_order_id}</h3>
      <p>
        {item.client_name} · {item.serial_no} · technician {item.technician_id}
      </p>
      <p className="muted">
        Version {item.version} · hash <code>{shortHash(item.canonical_hash)}</code>
      </p>
      {!active && !decided && (
        <p role="status">This version is no longer pending. Its controls are disabled.</p>
      )}
      {decided && (
        <p role="status">
          {decided}. This decision applies to version {item.version}.
        </p>
      )}
      <ul>
        {item.reasons.map((reason) => (
          <li key={`${reason.rule}:${reason.code}`}>{reason.message}</li>
        ))}
      </ul>
      <table>
        <caption>Requested parts</caption>
        <thead>
          <tr>
            <th>Part and source</th>
            <th>Quantity</th>
            <th>Coverage</th>
            <th className="num">Customer charge</th>
          </tr>
        </thead>
        <tbody>
          {item.lines.map((line) => (
            <tr key={line.part_id}>
              <th scope="row">
                {line.name}
                <small className="muted part-detail">
                  {line.part_id} · {line.warehouse_id ?? "Source not chosen"}
                </small>
              </th>
              <td>
                {line.qty} {line.unit}
              </td>
              <td>{line.coverage}</td>
              <td className="num">{formatRupees(line.amount_paise)}</td>
            </tr>
          ))}
        </tbody>
      </table>
      <dl className="facts">
        <dt>Customer charge</dt>
        <dd>{formatRupees(item.total_paise)}</dd>
        <dt>Already authorised this visit</dt>
        <dd>{formatRupees(item.caps.committed_paise)}</dd>
        <dt>Technician limit</dt>
        <dd>{formatRupees(item.caps.tech_cap_paise)}</dd>
        <dt>Client limit</dt>
        <dd>{formatRupees(item.caps.client_cap_paise)}</dd>
      </dl>
      <div className="stack">
        <label>
          Decision note (optional)
          <input
            value={note}
            maxLength={200}
            disabled={disabled}
            onChange={(event) => setNote(event.target.value)}
          />
        </label>
        {error && (
          <p role="alert" className="error">
            {error}
          </p>
        )}
        <div className="row">
          <button type="button" disabled={disabled} onClick={() => void decide("approved")}>
            {busy ? "Saving…" : "Approve"}
          </button>
          <button type="button" disabled={disabled} onClick={() => void decide("rejected")}>
            Reject
          </button>
        </div>
      </div>
    </section>
  );
}
