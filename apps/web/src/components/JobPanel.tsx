import type { JobContext } from "../core/api";
import { formatRupees } from "../core/money";
import { DataTable, type Column } from "./ui/DataTable";

type StockLine = JobContext["stock"][number];

const COLUMNS: Column<StockLine>[] = [
  { key: "warehouse", header: "Warehouse", title: true, cell: (line) => line.warehouse_id },
  {
    key: "part",
    header: "Part",
    cell: (line) => (
      <>
        {line.name}
        <small className="muted part-detail">{line.part_id}</small>
      </>
    ),
  },
  {
    key: "available",
    header: "Available",
    align: "end",
    cell: (line) => (
      <span className="tnum">
        {line.available} {line.unit}
      </span>
    ),
  },
];

export function JobPanel({ job }: { job: JobContext }) {
  return (
    <section className="card stack" aria-labelledby="job-panel">
      <h3 id="job-panel">
        {job.work_order_id} · {job.client_name}
      </h3>
      <p className="muted">
        Asset {job.serial_no} · contract {job.contract_id ?? "none"} · work order{" "}
        {job.status.replaceAll("_", " ")}
      </p>
      <dl className="facts">
        <dt>Technician limit</dt>
        <dd className="money">{formatRupees(job.tech_cap_paise)}</dd>
        <dt>Client pre-approval limit</dt>
        <dd className="money">{formatRupees(job.client_preapproval_cap_paise)}</dd>
      </dl>
      <h4>Stock</h4>
      <DataTable
        caption="Stock"
        columns={COLUMNS}
        rows={job.stock}
        rowKey={(line) => `${line.warehouse_id}-${line.part_id}`}
      />
    </section>
  );
}
