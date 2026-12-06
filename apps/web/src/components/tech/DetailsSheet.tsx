import { Fragment } from "react";
import type { JobContext, ReceiptView } from "../../core/api";
import type { Copy } from "../../core/copy";
import { formatRupeesShort } from "../../core/money";
import { InvoiceStatus } from "../InvoiceStatus";
import { JobTimeline } from "../JobTimeline";
import { ReportEditor } from "../report/ReportEditor";
import { ReservationCard } from "../ReservationCard";
import { Icon } from "../ui/Icon";
import { Sheet } from "../ui/Sheet";

// The receipt number, when it was saved, and what is still reserved. Not needed to do the job, so
// it sits behind one tap.
export function DetailsSheet({
  copy,
  workOrderId,
  tick,
  receipt,
  context,
  onClose,
}: {
  copy: Copy;
  workOrderId: string;
  tick: number;
  receipt: ReceiptView | null;
  context: JobContext | null;
  onClose(): void;
}) {
  const operationId = receipt?.receipt.operation_id;
  const syncText =
    receipt?.erp.status === "SYNCED"
      ? copy.syncOk
      : receipt?.erp.status === "FAILED"
        ? receipt.outcome === "REPAIR_AUTHORISED"
          ? copy.syncRefused
          : copy.syncLate
        : copy.syncPending;
  const savedAt = receipt
    ? new Date(receipt.committed_at).toLocaleString([], {
        day: "numeric",
        month: "short",
        hour: "2-digit",
        minute: "2-digit",
      })
    : null;
  return (
    <Sheet title={copy.savedDetails} closeLabel={copy.detailsClose} onClose={onClose}>
      {receipt && (
        <section className="details-card" aria-label={copy.savedDetails}>
          <div className="details-status">
            <span className="details-status-icon" aria-hidden="true">
              <Icon name="check" size={18} />
            </span>
            <div>
              <strong>{copy.saved}</strong>
              {savedAt && <span className="muted">{savedAt}</span>}
            </div>
          </div>
          <div className={`details-sync details-sync-${receipt.erp.status.toLowerCase()}`}>
            <Icon
              name={
                receipt.erp.status === "SYNCED"
                  ? "check"
                  : receipt.erp.status === "FAILED"
                    ? "warning"
                    : "clock"
              }
              size={18}
            />
            <span>{syncText}</span>
          </div>
        </section>
      )}
      {receipt?.invoice && (
        <div className="details-card">
          <InvoiceStatus invoice={receipt.invoice} />
        </div>
      )}
      {context && (
        <div className="details-card">
          <ReservationCard context={context} />
        </div>
      )}
      {operationId && (
        <details className="details-reference">
          <summary>{copy.technicalReference}</summary>
          <dl className="facts">
            <dt>{copy.operationReference}</dt>
            <dd>
              <code title={operationId}>{operationId}</code>
            </dd>
          </dl>
        </details>
      )}
      {context?.rate_cards && context.rate_cards.length > 0 && (
        <section className="details-card stack" aria-label="Service rate card">
          <h3>Service rate card</h3>
          <dl className="facts">
            {context.rate_cards.map((rc) => (
              <Fragment key={rc.service_id}>
                <dt>{rc.name}</dt>
                <dd>
                  {formatRupeesShort(rc.rate_paise)} / {rc.unit}
                </dd>
              </Fragment>
            ))}
          </dl>
        </section>
      )}
      <ReportEditor copy={copy} workOrderId={workOrderId} tick={tick} />
      <JobTimeline workOrderId={workOrderId} tick={tick} compact />
    </Sheet>
  );
}
