import { useEffect, useState } from "react";
import { useLocation } from "react-router-dom";
import { clockTime, NOT_AVAILABLE, type OpsDashboard } from "../../core/dashboard";
import {
  cancelSentence,
  erpSentence,
  repeatsSentence,
  stockSentence,
  teamSentence,
  valueSentence,
  voiceSentence,
  waitingSentence,
} from "../../core/insights";
import { seconds } from "../../core/latency";
import { formatRupeesShort } from "../../core/money";
import { formatQty } from "../../core/units";
import { DashError, Widget } from "../dash/StatTile";
import { DataTable, type Column } from "../ui/DataTable";
import { Skeleton } from "../ui/Skeleton";
import { ChartFigure, Donut, Dots, HBars, RangeBar, StackedBar, type BarItem } from "./charts";

type Failure = OpsDashboard["erp"]["failures"][number];
type Stock = OpsDashboard["stock_risk"][number];

const STOCK_ROWS = 6;

function Window({ children }: { children: string }) {
  return <span className="window-tag">{children}</span>;
}

function ManagerWait({ waiting }: { waiting: OpsDashboard["waiting_on_manager"] }) {
  const { bands } = waiting;
  const items: BarItem[] = [
    {
      key: "a",
      label: "Under 5 min",
      value: bands.under_5_min,
      text: String(bands.under_5_min),
      fill: "go",
    },
    {
      key: "b",
      label: "5 to 15 min",
      value: bands.from_5_to_15_min,
      text: String(bands.from_5_to_15_min),
      fill: "warn",
    },
    {
      key: "c",
      label: "Over 15 min",
      value: bands.over_15_min,
      text: String(bands.over_15_min),
      fill: "stop",
    },
  ];
  return (
    <ChartFigure
      sentence={waitingSentence(waiting)}
      head={["How long", "Requests"]}
      rows={items.map((item) => [String(item.label), item.text])}
    >
      <HBars items={items} />
    </ChartFigure>
  );
}

function OfficeSystem({ erp }: { erp: OpsDashboard["erp"] }) {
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
  const parts = [
    { label: "Synced", value: erp.synced, fill: "go" as const },
    { label: "Pending", value: erp.pending, fill: "warn" as const },
    { label: "Failed", value: erp.failed, fill: "stop" as const },
  ];
  return (
    <div className="stack">
      <ChartFigure
        sentence={erpSentence(erp)}
        head={["Status", "Updates"]}
        rows={parts.map((part) => [part.label, part.value])}
      >
        <StackedBar parts={parts} />
      </ChartFigure>
      <p className="muted">Last synced {clockTime(erp.last_synced_at)}.</p>
      {erp.failures.length > 0 && (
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

function Voice({ voice }: { voice: OpsDashboard["voice"] }) {
  const latency = voice.reply_latency_24h;
  const measured = latency.samples > 0 && latency.p50_ms !== null;
  const top = Math.max(3000, latency.p90_ms ?? 0, latency.p50_ms ?? 0);
  return (
    <div className="stack">
      <ChartFigure
        sentence={voiceSentence(voice)}
        head={["Figure", "Value"]}
        rows={[
          ["Median reply time", latency.p50_ms === null ? NOT_AVAILABLE : seconds(latency.p50_ms)],
          ["Slowest 1 in 10", latency.p90_ms === null ? NOT_AVAILABLE : seconds(latency.p90_ms)],
          ["Replies measured", latency.samples],
        ]}
      >
        {measured && (
          <RangeBar
            median={latency.p50_ms!}
            slow={latency.p90_ms}
            max={top}
            medianText={seconds(latency.p50_ms!)}
            slowText={latency.p90_ms === null ? null : seconds(latency.p90_ms)}
          />
        )}
      </ChartFigure>
      <dl className="stat-row">
        <div>
          <dt>Replies measured</dt>
          <dd>{latency.samples}</dd>
        </div>
        <div>
          <dt>Sessions</dt>
          <dd>{voice.sessions_24h}</dd>
        </div>
        <div>
          <dt>Reconnects</dt>
          <dd>{voice.reconnects_24h}</dd>
        </div>
      </dl>
      <p className="muted">
        From the end of the technician&apos;s speech to the first agent audio.
      </p>
    </div>
  );
}

function StockCard({ rows }: { rows: Stock[] }) {
  const [all, setAll] = useState(false);
  const shown = all ? rows : rows.slice(0, STOCK_ROWS);
  const items: BarItem[] = shown.map((row) => ({
    key: `${row.warehouse_id}:${row.part_id}`,
    label: row.part_name,
    note: row.warehouse_name,
    value: row.available,
    of: row.max_qty,
    text:
      row.status === "out"
        ? "Out"
        : `${formatQty(row.available, row.unit)} of ${formatQty(row.max_qty, row.unit)}`,
    fill: row.status === "out" ? "stop" : "warn",
  }));
  return (
    <div className="stack">
      <ChartFigure
        sentence={stockSentence(rows)}
        head={["Part", "Where", "Available", "One repair may take"]}
        rows={rows.map((row) => [
          row.part_name,
          row.warehouse_name,
          formatQty(row.available, row.unit),
          formatQty(row.max_qty, row.unit),
        ])}
      >
        {rows.length > 0 && <HBars items={items} />}
      </ChartFigure>
      {rows.length > STOCK_ROWS && (
        <div className="show-more">
          <button type="button" onClick={() => setAll((value) => !value)}>
            {all ? "Show fewer" : `Show all ${rows.length}`}
          </button>
        </div>
      )}
      {rows.length > 0 && (
        <p className="muted">
          A full bar is what one repair may take. This is not a reorder level; none is stored.
        </p>
      )}
    </div>
  );
}

function ClientValue({ rows }: { rows: OpsDashboard["value_by_client_30d"] }) {
  const items: BarItem[] = rows.map((row) => ({
    key: row.client_id,
    label: row.client_name,
    note: `Limit per visit ${formatRupeesShort(row.visit_cap_paise)}`,
    value: row.authorised_paise,
    text: `${formatRupeesShort(row.authorised_paise)} · ${row.jobs} ${row.jobs === 1 ? "job" : "jobs"}`,
    fill: "accent",
  }));
  return (
    <div className="stack">
      <ChartFigure
        sentence={valueSentence(rows)}
        head={["Client", "Authorised", "Jobs"]}
        rows={rows.map((row) => [
          row.client_name,
          formatRupeesShort(row.authorised_paise),
          row.jobs,
        ])}
      >
        {rows.length > 0 && <HBars items={items} />}
      </ChartFigure>
      {rows.length > 0 && <p className="muted">The limit is per visit, not per month.</p>}
    </div>
  );
}

function Repeats({ rows }: { rows: OpsDashboard["repeats"] }) {
  return (
    <ChartFigure
      sentence={repeatsSentence(rows)}
      head={["Unit", "Part", "Times", "Days since last"]}
      rows={rows.map((row) => [row.serial_no, row.part_name, row.times, row.days_since_last])}
    >
      {rows.length > 0 && (
        <ul className="repeat-list">
          {rows.map((row) => (
            <li key={`${row.serial_no}:${row.part_id}`}>
              <span className="hbar-label">
                {row.part_name}
                <small className="muted">
                  {row.serial_no} · {row.client_name}
                </small>
              </span>
              <Dots times={row.times} fill="stop" />
              <span className="hbar-value tnum">
                {row.times} times, {row.days_since_last} days ago
              </span>
            </li>
          ))}
        </ul>
      )}
    </ChartFigure>
  );
}

function Cancellations({ data }: { data: OpsDashboard["cancellations_7d"] }) {
  const items: BarItem[] = [
    {
      key: "released",
      label: "Released",
      value: data.released_paise,
      text: formatRupeesShort(data.released_paise),
      fill: "accent",
    },
    {
      key: "credit",
      label: `Credit notes (${data.credit_notes})`,
      value: data.credit_note_paise,
      text: formatRupeesShort(data.credit_note_paise),
      fill: "muted",
    },
  ];
  return (
    <ChartFigure
      sentence={cancelSentence(data)}
      head={["Figure", "Value"]}
      rows={[
        ["Cancelled", data.count],
        ["Released", formatRupeesShort(data.released_paise)],
        ["Credit notes", data.credit_notes],
        ["Credit note value", formatRupeesShort(data.credit_note_paise)],
      ]}
    >
      {data.count > 0 && <HBars items={items} />}
    </ChartFigure>
  );
}

function Team({ team }: { team: OpsDashboard["team_health"] }) {
  const total = team.active + team.invited + team.disabled;
  return (
    <ChartFigure
      sentence={teamSentence(team)}
      head={["Status", "People"]}
      rows={[
        ["Active", team.active],
        ["Invited", team.invited],
        ["Disabled", team.disabled],
      ]}
    >
      {total > 0 && (
        <Donut
          centre={String(total)}
          caption="people"
          parts={[
            { label: "Active", value: team.active, fill: "go" },
            { label: "Invited", value: team.invited, fill: "warn" },
            { label: "Disabled", value: team.disabled, fill: "muted" },
          ]}
        />
      )}
    </ChartFigure>
  );
}

// How are we doing: each card says how far back it looks and gives its point in one sentence. The
// per-visit limit is only ever written beside a client, never drawn against a 30 day total.
export function InsightsTab({
  ops,
  loading,
  failed,
  onRetry,
}: {
  ops: OpsDashboard | null;
  loading: boolean;
  failed: boolean;
  onRetry(): void;
}) {
  const hash = useLocation().hash;
  const ready = ops !== null;
  useEffect(() => {
    if (!ready || !hash) return;
    document.getElementById(hash.slice(1))?.scrollIntoView?.({ block: "start" });
  }, [hash, ready]);

  if (loading) return <Skeleton lines={4} />;
  if (!ops) return failed ? <DashError onRetry={onRetry} /> : null;
  return (
    <div className="insights-grid">
      <div className="anchor" id="manager-wait">
        <Widget id="wait-heading" title="Manager wait" aside={<Window>Now</Window>}>
          <ManagerWait waiting={ops.waiting_on_manager} />
        </Widget>
      </div>
      <div className="anchor" id="office-sync">
        <Widget id="erp-heading" title="Office system" aside={<Window>All time</Window>}>
          <OfficeSystem erp={ops.erp} />
        </Widget>
      </div>
      <div className="anchor" id="voice">
        <Widget id="voice-heading" title="Voice" aside={<Window>24 hours</Window>}>
          <Voice voice={ops.voice} />
        </Widget>
      </div>
      <div className="anchor" id="stock-card">
        <Widget id="stock-heading" title="Stock" aside={<Window>Now</Window>}>
          <StockCard rows={ops.stock_risk} />
        </Widget>
      </div>
      <Widget id="value-heading" title="Authorised value" aside={<Window>30 days</Window>}>
        <ClientValue rows={ops.value_by_client_30d} />
      </Widget>
      <Widget id="repeats-heading" title="Repeat repairs" aside={<Window>90 days</Window>}>
        <Repeats rows={ops.repeats} />
      </Widget>
      <Widget id="cancel-heading" title="Cancellations" aside={<Window>7 days</Window>}>
        <Cancellations data={ops.cancellations_7d} />
      </Widget>
      <Widget id="team-heading" title="Team" aside={<Window>Now and 7 days</Window>}>
        <Team team={ops.team_health} />
      </Widget>
    </div>
  );
}
