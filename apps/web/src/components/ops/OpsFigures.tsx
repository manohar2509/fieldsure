import { DashError, StatTile, Widget } from "../dash/StatTile";
import { Chip } from "../ui/Chip";
import { DataTable, type Column } from "../ui/DataTable";
import {
  ageLabel,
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
export function OpsFigures({
  ops,
  failed,
  loading,
  onRetry,
}: {
  ops: OpsDashboard | null;
  failed: boolean;
  loading: boolean;
  onRetry(): void;
}) {
  if (loading) return null;
  if (!ops) return failed ? <DashError onRetry={onRetry} /> : null;
  const erpProblem = ops.erp.failed > 0;
  const waitingOld = (ops.waiting_on_manager.oldest_seconds ?? 0) > 900;
  return (
    <>
      <div className="stat-grid">
        <StatTile
          label="Waiting on a manager"
          tone={waitingOld ? "stop" : ops.waiting_on_manager.count > 0 ? "warn" : "plain"}
          value={ops.waiting_on_manager.count}
          sub={
            ops.waiting_on_manager.count === 0
              ? "Nothing is waiting"
              : `Oldest ${ageLabel(ops.waiting_on_manager.oldest_seconds)}`
          }
          onRetry={onRetry}
        />
        <StatTile
          label="Office system sync"
          tone={erpProblem ? "stop" : ops.erp.pending > 0 ? "warn" : "ok"}
          value={erpProblem ? `${ops.erp.failed} failed` : "No failures"}
          sub={`${ops.erp.pending} pending${
            ops.erp.oldest_pending_seconds === null
              ? ""
              : `, oldest ${ageLabel(ops.erp.oldest_pending_seconds)}`
          }`}
          onRetry={onRetry}
        />
        <StatTile
          label="Voice sessions open"
          value={ops.voice.open_sessions}
          sub={`${ops.voice.reconnects_24h} reconnects in 24 hours`}
          onRetry={onRetry}
        />
        <StatTile
          label="Open pool"
          tone={ops.pool.count > 0 ? "warn" : "plain"}
          value={ops.pool.count}
          sub={
            ops.pool.count === 0
              ? "Nothing unclaimed"
              : `Oldest ${ageLabel(ops.pool.oldest_seconds)}`
          }
          onRetry={onRetry}
        />
      </div>
      <div className="dash-grid two">
        <Widget
          id="states-heading"
          title="Jobs by state"
          aside={<span className="muted tnum">{ops.jobs_by_state.total} jobs</span>}
        >
          <JobStates jobs={ops.jobs_by_state} />
          <p className="muted">Draft in progress includes approved drafts waiting for read-back.</p>
        </Widget>
        <Widget id="techs-heading" title="Technicians now">
          <Technicians rows={ops.technicians} />
        </Widget>
      </div>
      <div className="dash-grid even">
        <Widget id="erp-heading" title="Office system updates">
          <ErpSync erp={ops.erp} />
        </Widget>
        <Widget id="voice-heading" title="Voice health">
          <VoiceHealth voice={ops.voice} />
        </Widget>
      </div>
      <div className="dash-grid even">
        <Widget id="stock-heading" title="Stock that cannot serve a request">
          <StockRisk rows={ops.stock_risk} />
        </Widget>
        <Widget id="repeats-heading" title="Repeat repairs, 90 days">
          <Repeats rows={ops.repeats} />
        </Widget>
        <Widget id="cancel-heading" title="Cancellations, 7 days">
          {ops.cancellations_7d.count === 0 ? (
            <p className="muted">No cancellations in 7 days.</p>
          ) : (
            <p>
              <strong className="tnum">{ops.cancellations_7d.count}</strong> cancelled,{" "}
              {formatRupeesShort(ops.cancellations_7d.released_paise)} released.{" "}
              {ops.cancellations_7d.credit_notes} credit notes,{" "}
              {formatRupeesShort(ops.cancellations_7d.credit_note_paise)}.
            </p>
          )}
        </Widget>
        <Widget id="value-heading" title="Authorised value by client, 30 days">
          <ClientValues rows={ops.value_by_client_30d} />
        </Widget>
      </div>
      <Widget id="health-heading" title="Team health">
        <p>
          {ops.team_health.active} active, {ops.team_health.invited} invited,{" "}
          {ops.team_health.disabled} disabled. {ops.team_health.signed_in_7d} signed in during the
          last 7 days, {ops.team_health.never_signed_in} never signed in. Last sign-in{" "}
          {clockTime(ops.team_health.last_sign_in_at)}.
        </p>
      </Widget>
    </>
  );
}

function JobStates({ jobs }: { jobs: OpsDashboard["jobs_by_state"] }) {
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

function Technicians({ rows }: { rows: TeamMember[] }) {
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

function ErpSync({ erp }: { erp: OpsDashboard["erp"] }) {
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

function VoiceHealth({ voice }: { voice: OpsDashboard["voice"] }) {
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

function StockRisk({ rows }: { rows: Stock[] }) {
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

function Repeats({ rows }: { rows: RepeatRepair[] }) {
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

function ClientValues({ rows }: { rows: ClientValue[] }) {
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
