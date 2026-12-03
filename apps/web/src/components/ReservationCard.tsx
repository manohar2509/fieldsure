import type { JobContext } from "../core/api";
import { formatRupees } from "../core/money";

export function ReservationCard({ context }: { context: JobContext }) {
  if (context.status !== "authorised" || !context.source_operation_id) return null;
  const lines = context.reservation_lines ?? [];
  return (
    <section className="card" aria-labelledby="reservation-heading">
      <h3 id="reservation-heading">Authorised scope remaining</h3>
      <p>
        Customer estimate: <strong>{formatRupees(context.estimate_paise)}</strong>
      </p>
      <p>
        If the customer declines unused quantities, tell the voice assistant which part and how much
        to cancel. Review its cancellation read-back, then confirm. Used or dispatched quantities
        cannot be cancelled here.
      </p>
      <table>
        <caption>Reservation balances</caption>
        <thead>
          <tr>
            <th>Part and source</th>
            <th>Unused, undispatched</th>
            <th>Used or dispatched</th>
          </tr>
        </thead>
        <tbody>
          {lines.map((line) => (
            <tr key={line.reservation_id}>
              <th scope="row">
                {line.name}
                <small className="muted part-detail">{line.warehouse_id}</small>
              </th>
              <td>
                {line.remaining_qty - line.dispatched_qty} {line.unit}
              </td>
              <td>
                {line.issued_qty + line.dispatched_qty} {line.unit}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      <p className="muted">
        Cancellation reduces reserved quantities and the estimate. It does not issue stock or create
        a refund.
      </p>
    </section>
  );
}
