import { formatRupees } from "../core/money";
import { useResource } from "../hooks";
import { useServices } from "../services";

export function ReceiptPanel({ operationId, tick }: { operationId: string; tick: number }) {
  const services = useServices();
  const result = useResource(
    services ? operationId : null,
    () => services!.api.getReceipt(operationId),
    tick,
  );
  const view = result.data;
  const cancellation = view?.receipt.kind === "cancel";
  return (
    <section className="card" aria-labelledby="receipt-heading">
      <h3 id="receipt-heading">
        {cancellation ? "Cancellation receipt" : "Authorisation receipt"}
      </h3>
      {result.error && (
        <p className="error" role="alert">
          {result.error}
        </p>
      )}
      {!view && !result.error && <p>Loading receipt.</p>}
      {view && (
        <>
          <p>
            {cancellation
              ? "Cancellation saved. Authorised scope was reduced; on-hand stock is unchanged."
              : "Repair authorised. The repair is not complete yet."}
          </p>
          <dl className="facts">
            <dt>Receipt</dt>
            <dd>
              <code>{view.receipt.operation_id}</code>
            </dd>
            <dt>Work order</dt>
            <dd>{view.work_order_id}</dd>
            {cancellation && (
              <>
                <dt>Original authorisation</dt>
                <dd>
                  <code>{view.receipt.original_operation_id}</code>
                </dd>
              </>
            )}
            <dt>{cancellation ? "Authorisation value released" : "Authorised customer charge"}</dt>
            <dd>{formatRupees(view.receipt.total_paise)}</dd>
            {cancellation && view.receipt.remaining_total_paise != null && (
              <>
                <dt>Remaining customer estimate</dt>
                <dd>{formatRupees(view.receipt.remaining_total_paise)}</dd>
              </>
            )}
            <dt>Saved</dt>
            <dd>{new Date(view.committed_at).toLocaleString()}</dd>
          </dl>
          <h4>ERP sync</h4>
          <p role="status">
            {view.erp.status === "SYNCED"
              ? "ERP sync complete."
              : view.erp.status === "FAILED"
                ? `ERP sync failed. The ${cancellation ? "cancellation" : "authorisation"} is saved; ERP records need attention.`
                : `${cancellation ? "Cancellation" : "Authorisation"} saved. ERP sync is pending.`}
          </p>
          <p className="muted">
            Attempts: {view.erp.attempts}
            {result.error ? " · Status may be out of date." : ""}
          </p>
          {view.erp.last_error && <p className="error">{view.erp.last_error}</p>}
          {view.erp.erp_ref && (
            <details>
              <summary>ERP references</summary>
              <pre>{JSON.stringify(view.erp.erp_ref, null, 2)}</pre>
            </details>
          )}
        </>
      )}
    </section>
  );
}
