import { useState } from "react";
import type { Api, JobContext } from "../../core/api";
import { formatQty } from "../../core/units";
import { Chip } from "../ui/Chip";

const STATE_WORD: Record<string, string> = {
  requested: "Requested from purchasing",
  ordered: "Ordered",
  received: "Received",
};

// Parts FieldSure asked purchasing for. The ERP Purchase Receipt marks a part received; this
// button is the office override when the ERP is behind. The technician has no such button.
export function PartsToOrder({
  context,
  api,
  onChanged,
}: {
  context: JobContext;
  api: Api;
  onChanged(): void;
}) {
  const [busy, setBusy] = useState<number | null>(null);
  const [error, setError] = useState<string | null>(null);
  const lines = (context.reservation_lines ?? []).filter(
    (line) => line.fulfilment && line.remaining_qty > 0,
  );
  if (lines.length === 0) return null;
  const mark = (number: number, operationId: string) => {
    if (!api.markPartReceived) return;
    setBusy(number);
    setError(null);
    api
      .markPartReceived(context.work_order_id, number, {
        expected_work_order_version: context.work_order_version,
        original_operation_id: operationId,
      })
      .then(onChanged)
      .catch((err) => setError(err instanceof Error ? err.message : String(err)))
      .finally(() => setBusy(null));
  };
  return (
    <section aria-labelledby="parts-to-order-heading">
      <h3 id="parts-to-order-heading">Parts to order</h3>
      <ul className="plain-list">
        {lines.map((line) => (
          <li key={line.reservation_id}>
            <strong>{line.name}</strong>
            {": "}
            {formatQty(line.remaining_qty, line.unit)}{" "}
            <Chip tone={line.fulfilment === "received" ? "ok" : "warn"}>
              {STATE_WORD[line.fulfilment ?? ""] ?? line.fulfilment}
            </Chip>
            {line.fulfilment !== "received" && line.eta_days_min != null && (
              <span className="muted">
                {" "}
                about {line.eta_days_min} to {line.eta_days_max} days
              </span>
            )}
            {line.fulfilment === "received" && line.received_via && (
              <span className="muted">
                {" "}
                {line.received_via === "ops" ? "marked by the office" : "from the purchase receipt"}
              </span>
            )}
            {line.fulfilment !== "received" && api.markPartReceived && (
              <button
                type="button"
                className="sm"
                disabled={busy === line.original_line_no}
                onClick={() => mark(line.original_line_no, line.original_operation_id)}
              >
                Mark received
              </button>
            )}
          </li>
        ))}
      </ul>
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
    </section>
  );
}
