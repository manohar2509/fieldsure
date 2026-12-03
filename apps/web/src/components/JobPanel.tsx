import type { JobContext } from "../core/api";
import { formatRupees } from "../core/money";

export function JobPanel({ job }: { job: JobContext }) {
  return (
    <section className="card" aria-labelledby="job-panel">
      <h3 id="job-panel">
        {job.work_order_id} · {job.client_name}
      </h3>
      <p className="muted">
        Asset {job.serial_no} · contract {job.contract_id ?? "none"} · status {job.status}
      </p>
      <dl className="facts">
        <dt>Technician limit</dt>
        <dd>{formatRupees(job.tech_cap_paise)}</dd>
        <dt>Client pre-approval limit</dt>
        <dd>{formatRupees(job.client_preapproval_cap_paise)}</dd>
      </dl>
      <table>
        <caption>Stock</caption>
        <thead>
          <tr>
            <th scope="col">Warehouse</th>
            <th scope="col">Part</th>
            <th scope="col" className="num">
              Available
            </th>
          </tr>
        </thead>
        <tbody>
          {job.stock.map((line) => (
            <tr key={`${line.warehouse_id}-${line.part_id}`}>
              <th scope="row">{line.warehouse_id}</th>
              <td>
                {line.name}
                <small className="muted part-detail">{line.part_id}</small>
              </td>
              <td className="num">
                {line.available} {line.unit}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </section>
  );
}
