import type { JobContext } from "../core/api";
import { formatRupeesShort } from "../core/money";
import { warehouseKinds } from "../core/techStage";
import { formatQty } from "../core/units";
import { useCopy } from "../copy";
import { sourceText } from "./tech/Basket";

// What is still reserved on an authorised job, in plain words. No ids.
export function ReservationCard({ context }: { context: JobContext }) {
  const copy = useCopy();
  if (context.status !== "authorised" || !context.source_operation_id) return null;
  const kinds = warehouseKinds(context);
  const lines = (context.reservation_lines ?? []).filter(
    (line) => line.remaining_qty - line.dispatched_qty > 0,
  );
  return (
    <section aria-labelledby="reservation-heading">
      <h3 id="reservation-heading">{copy.stockLeft}</h3>
      <p>{copy.customerTotal(formatRupeesShort(context.estimate_paise))}</p>
      <ul className="plain-list">
        {lines.map((line) => (
          <li key={line.reservation_id}>
            <strong>{line.name}</strong>
            {": "}
            {formatQty(line.remaining_qty - line.dispatched_qty, line.unit)} {copy.unusedQty}
            {sourceText(copy, kinds[line.warehouse_id]) &&
              ` · ${sourceText(copy, kinds[line.warehouse_id])}`}
          </li>
        ))}
      </ul>
    </section>
  );
}
