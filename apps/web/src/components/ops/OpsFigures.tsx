import { Chip } from "../ui/Chip";
import { DataTable, type Column } from "../ui/DataTable";
import {
  clockTime,
  JOB_STATES,
  NOT_AVAILABLE,
  stateLabel,
  type OpsDashboard,
  type RepeatRepair,
  type TeamMember,
} from "../../core/dashboard";
import { seconds } from "../../core/latency";
import { formatQty } from "../../core/units";
import { formatRupeesShort } from "../../core/money";

type Failure = OpsDashboard["erp"]["failures"][number];
type Stock = OpsDashboard["stock_risk"][number];
type ClientValue = OpsDashboard["value_by_client_30d"][number];

const ms = (value: number | null | undefined) =>
  value === null || value === undefined ? NOT_AVAILABLE : seconds(value);

// Ops sees counts and ages of work waiting on a manager and nothing of the request itself: no
// money of one request, no manager's note, no decision. The server does not send them either.
// These are the pieces of the Overview and Watch areas; `OverviewTab` lays them out.

export function JobStates({ jobs }: { jobs: OpsDashboard["jobs_by_state"] }) {
  if (jobs.total === 0) return <p className="muted">There are no jobs yet.</p>;
  return (
    <>
      <div className="state-bar" aria-hidden="true">
        {JOB_STATES.filter((state) => jobs[state.key] > 0).map((state) => (
          <span
            key={state.key}
            className={`tone-${state.tone}`}
            style={{ flexGrow: jobs[state.key] }}
          />
        ))}
      </div>
      <ul className="state-legend">
        {JOB_STATES.map((state) => (
          <li key={state.key}>
            <span className={`swatch tone-${state.tone}`} aria-hidden="true" />
            <span>{state.label}</span>
            <span className="num">{jobs[state.key]}</span>
          </li>
        ))}
      </ul>
    </>
  );
}

export function Technicians({ rows }: { rows: TeamMember[] }) {
  if (rows.length === 0) return <p className="muted">No technicians yet.</p>;
  const columns: Column<TeamMember>[] = [
    {
      key: "name",
      header: "Name",
      title: true,
      cell: (member) => member.name,
    },
    {
      key: "state",
      header: "State",
      cell: (member) => {
        const state = stateLabel(member.state);
        return <Chip tone={state.tone}>{state.text}</Chip>;
      },
    },
    {
      key: "jobs",
      header: "Open jobs",
      align: "end",
      cell: (member) => <span className="tnum">{member.open_jobs}</span>,
    },
    { key: "last", header: "Last activity", cell: (member) => clockTime(member.last_activity_at) },
  ];
  return <DataTable caption="Technicians" columns={columns} rows={rows} rowKey={(m) => m.id} />;
}

export function ErpSync({ erp }: { erp: OpsDashboard["erp"] }) {
  const columns: Column<Failure>[] = [
    { key: "wo", header: "Work order", title: true, cell: (row) => row.work_order_id },
    { key: "kind", header: "Kind", cell: (row) => row.kind },
    {
      key: "tries",
      header: "Tries",
      align: "end",
      cell: (row) => <span className="tnum">{row.attempts}</span>,
    },
    { key: "reason", header: "Reason", cell: (row) => row.last_error ?? "No reason recorded" },
    { key: "since", header: "Since", cell: (row) => clockTime(row.created_at) },
  ];
  return (
    <div className="stack">
      <p>
        {erp.pending} pending, {erp.failed} failed, {erp.synced} synced. Last synced{" "}
        {clockTime(erp.last_synced_at)}.
      </p>
      {erp.failures.length === 0 ? (
        <p className="muted">No failed rows.</p>
      ) : (
        <DataTable
          caption="Failed office system updates"
          columns={columns}
          rows={erp.failures}
          rowKey={(row) => `${row.work_order_id}:${row.kind}:${row.created_at}`}
        />
      )}
    </div>
  );
}

export function VoiceHealth({ voice }: { voice: OpsDashboard["voice"] }) {
  const latency = voice.reply_latency_24h;
  return (
    <div className="stack">
      <dl className="stat-row">
        <div>
          <dt>Open now</dt>
          <dd>{voice.open_sessions}</dd>
        </div>
        <div>
          <dt>Sessions, 24 hours</dt>
          <dd>{voice.sessions_24h}</dd>
        </div>
        <div>
          <dt>Reconnects, 24 hours</dt>
          <dd>{voice.reconnects_24h}</dd>
        </div>
      </dl>
      {latency.samples === 0 ? (
        <p className="muted">No replies measured in the last 24 hours.</p>
      ) : (
        <dl className="stat-row">
          <div>
            <dt>Reply time, median</dt>
            <dd>{ms(latency.p50_ms)}</dd>
          </div>
          <div>
            <dt>Slowest 1 in 10</dt>
            <dd>{ms(latency.p90_ms)}</dd>
          </div>
          <div>
            <dt>Replies measured</dt>
            <dd>{latency.samples}</dd>
          </div>
        </dl>
      )}
      <p className="muted">
        From the end of the technician&apos;s speech to the first agent audio.
      </p>
    </div>
  );
}

export function StockRisk({ rows }: { rows: Stock[] }) {
  if (rows.length === 0) return <p className="muted">Every van and depot can serve a request.</p>;
  const columns: Column<Stock>[] = [
    { key: "part", header: "Part", title: true, cell: (row) => row.part_name },
    { key: "where", header: "Where", cell: (row) => row.warehouse_name },
    {
      key: "free",
      header: "Free",
      cell: (row) => (
        <Chip tone={row.status === "out" ? "stop" : "warn"}>
          {row.status === "out" ? "Out" : formatQty(row.available, row.unit)}
        </Chip>
      ),
    },
  ];
  return (
    <div className="stack">
      <DataTable
        caption="Stock risk"
        columns={columns}
        rows={rows}
        rowKey={(row) => `${row.warehouse_id}:${row.part_id}`}
      />
      <p className="muted">
        Below what one repair may take. This is not a reorder level; none is stored.
      </p>
    </div>
  );
}

export function Repeats({ rows }: { rows: RepeatRepair[] }) {
  if (rows.length === 0) return <p className="muted">No part was replaced twice on one unit.</p>;
  const columns: Column<RepeatRepair>[] = [
    {
      key: "unit",
      header: "Unit",
      title: true,
      cell: (row) => (
        <>
          {row.serial_no}
          <small className="muted"> · {row.client_name}</small>
        </>
      ),
    },
    { key: "part", header: "Part", cell: (row) => row.part_name },
    {
      key: "times",
      header: "Times",
      align: "end",
      cell: (row) => <span className="tnum">{row.times}</span>,
    },
    { key: "last", header: "Last", cell: (row) => `${row.days_since_last} days ago` },
  ];
  return (
    <DataTable
      caption="Repeat repairs"
      columns={columns}
      rows={rows}
      rowKey={(row) => `${row.serial_no}:${row.part_id}`}
    />
  );
}

export function ClientValues({ rows }: { rows: ClientValue[] }) {
  if (rows.length === 0) return <p className="muted">Nothing was authorised in 30 days.</p>;
  return (
    <div className="stack">
      <ul className="history-list">
        {rows.map((row) => (
          <li key={row.client_id}>
            <strong>{row.client_name}</strong>: {formatRupeesShort(row.authorised_paise)} in{" "}
            {row.jobs} jobs. Limit per visit {formatRupeesShort(row.visit_cap_paise)}.
          </li>
        ))}
      </ul>
      <p className="muted">The limit is per visit, not per month.</p>
    </div>
  );
}

export function Cancellations({ data }: { data: OpsDashboard["cancellations_7d"] }) {
  if (data.count === 0) return <p className="muted">No cancellations in 7 days.</p>;
  return (
    <p>
      <strong className="tnum">{data.count}</strong> cancelled,{" "}
      {formatRupeesShort(data.released_paise)} released. {data.credit_notes} credit notes,{" "}
      {formatRupeesShort(data.credit_note_paise)}.
    </p>
  );
}
