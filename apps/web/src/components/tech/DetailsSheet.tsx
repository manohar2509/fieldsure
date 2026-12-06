import type { JobContext, ReceiptView } from "../../core/api";
import type { Copy } from "../../core/copy";
import { InvoiceStatus } from "../InvoiceStatus";
import { JobTimeline } from "../JobTimeline";
import { ReportEditor } from "../report/ReportEditor";
import { ReservationCard } from "../ReservationCard";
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
  return (
    <Sheet title={copy.details} closeLabel={copy.detailsClose} onClose={onClose}>
      {receipt && (
        <dl className="facts">
          <dt>{copy.receiptNo}</dt>
          <dd>
            <code>{receipt.receipt.operation_id}</code>
          </dd>
          <dt>{copy.savedAt}</dt>
          <dd>{new Date(receipt.committed_at).toLocaleString()}</dd>
          <dt>{copy.office}</dt>
          <dd>
            {receipt.erp.status === "SYNCED"
              ? copy.syncOk
              : receipt.erp.status === "FAILED"
                ? receipt.outcome === "REPAIR_AUTHORISED"
                  ? copy.syncRefused
                  : copy.syncLate
                : copy.syncPending}
          </dd>
        </dl>
      )}
      <InvoiceStatus invoice={receipt?.invoice} />
      {context && <ReservationCard context={context} />}
      <ReportEditor copy={copy} workOrderId={workOrderId} tick={tick} />
      <JobTimeline workOrderId={workOrderId} tick={tick} compact />
    </Sheet>
  );
}
