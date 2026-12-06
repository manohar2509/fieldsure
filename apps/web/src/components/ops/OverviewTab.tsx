import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import {
  ageLabel,
  JOB_STATES,
  stateLabel,
  type OpsDashboard,
  type TeamMember,
} from "../../core/dashboard";
import type { ErpDelivery } from "../../core/api";
import { seconds } from "../../core/latency";
import { attentionItems, WAITING_LATE_SECONDS, type AttentionItem } from "../../core/opsModel";
import { useCopy } from "../../copy";
import { DashError, Widget } from "../dash/StatTile";
import { Chip } from "../ui/Chip";
import { EmptyState } from "../ui/EmptyState";
import { Icon } from "../ui/Icon";
import { Skeleton } from "../ui/Skeleton";
import { useNarrow } from "../ui/useNarrow";
import { HBars, StackedBar, type BarItem, type Fill, type Part } from "./charts";

const INSIGHTS = "/ops/insights";

function Attention({
  items,
  onAction,
}: {
  items: AttentionItem[];
  onAction(to: NonNullable<AttentionItem["action"]>["to"]): void;
}) {
  if (items.length === 0) {
    return (
      <EmptyState icon="check" title="Nothing needs you.">
        Updates to the office system, managers and stock are all fine.
      </EmptyState>
    );
  }
  return (
    <ol className="attention-list">
      {items.map((item) => (
        <li key={item.key} className={`attention attention-${item.tone}`}>
          <span className="attention-mark" aria-hidden="true">
            <Icon name={item.tone === "stop" ? "alert" : "warning"} size={18} />
          </span>
          <div className="attention-body">
            <strong>{item.title}</strong>
            <span className="muted">{item.detail}</span>
          </div>
          {item.action && (
            <button type="button" className="sm" onClick={() => onAction(item.action!.to)}>
              {item.action.label}
            </button>
          )}
        </li>
      ))}
    </ol>
  );
}

type Tone = "plain" | "ok" | "warn" | "stop";

interface HealthItem {
  key: string;
  label: string;
  value: string | number;
  sub: string;
  tone: Tone;
  // A thin bar under the figure. The number and the words carry the meaning, the bar the shape.
  bar: Part[] | null;
  // The label is the link: it covers the whole item. A figure with nowhere to go has no link.
  to?: string;
}

function healthItems(ops: OpsDashboard): HealthItem[] {
  const waiting = ops.waiting_on_manager;
  const latency = ops.voice.reply_latency_24h;
  const erpFailed = ops.erp.failed > 0;
  const jobs = ops.jobs_by_state.total;
  return [
    {
      key: "waiting",
      label: "Waiting on a manager",
      value: waiting.count,
      sub:
        waiting.count === 0 ? "Nothing is waiting" : `Oldest ${ageLabel(waiting.oldest_seconds)}`,
      tone: (waiting.oldest_seconds ?? 0) > WAITING_LATE_SECONDS ? "warn" : "plain",
      bar:
        waiting.count === 0
          ? null
          : [
              { label: "Under 5 min", value: waiting.bands.under_5_min, fill: "go" },
              { label: "5 to 15 min", value: waiting.bands.from_5_to_15_min, fill: "warn" },
              { label: "Over 15 min", value: waiting.bands.over_15_min, fill: "stop" },
            ],
      to: `${INSIGHTS}#manager-wait`,
    },
    {
      key: "sync",
      label: "Office system sync",
      value: erpFailed ? `${ops.erp.failed} failed` : "No failures",
      sub: `${ops.erp.pending} pending${
        ops.erp.oldest_pending_seconds === null
          ? ""
          : `, oldest ${ageLabel(ops.erp.oldest_pending_seconds)}`
      }`,
      tone: erpFailed ? "stop" : ops.erp.pending > 0 ? "warn" : "ok",
      bar: [
        { label: "Synced", value: ops.erp.synced, fill: "go" },
        { label: "Pending", value: ops.erp.pending, fill: "warn" },
        { label: "Failed", value: ops.erp.failed, fill: "stop" },
      ],
      to: `${INSIGHTS}#office-sync`,
    },
    {
      key: "voice",
      label: "Voice sessions open",
      value: ops.voice.open_sessions,
      sub:
        latency.samples === 0 || latency.p50_ms === null
          ? `${ops.voice.reconnects_24h} reconnects in 24 hours`
          : `Reply time ${seconds(latency.p50_ms)}, ${ops.voice.reconnects_24h} reconnects in 24 hours`,
      tone: "plain",
      bar:
        ops.voice.sessions_24h === 0
          ? null
          : [
              {
                label: "Reconnects",
                value: Math.min(ops.voice.reconnects_24h, ops.voice.sessions_24h),
                fill: "warn",
              },
              {
                label: "Sessions",
                value: Math.max(0, ops.voice.sessions_24h - ops.voice.reconnects_24h),
                fill: "line",
              },
            ],
      to: `${INSIGHTS}#voice`,
    },
    {
      key: "pool",
      label: "Open pool",
      value: ops.pool.count,
      sub:
        ops.pool.count === 0 ? "Nothing unclaimed" : `Oldest ${ageLabel(ops.pool.oldest_seconds)}`,
      tone: ops.pool.count > 0 ? "warn" : "plain",
      bar:
        ops.pool.count === 0 || jobs === 0
          ? null
          : [
              { label: "Unclaimed", value: ops.pool.count, fill: "warn" },
              { label: "Other jobs", value: Math.max(0, jobs - ops.pool.count), fill: "line" },
            ],
      to: ops.pool.count > 0 ? "/ops/jobs" : undefined,
    },
  ];
}

// Four quiet figures in one row. They say how things stand and, where there is somewhere to go,
// take the person there.
function HealthStrip({ ops }: { ops: OpsDashboard }) {
  return (
    <div className="health-strip">
      {healthItems(ops).map((item) => {
        const label = (
          <>
            <span className={`health-dot health-${item.tone}`} aria-hidden="true" />
            {item.label}
          </>
        );
        return (
          <section
            key={item.key}
            className={`health-item${item.to ? " has-link" : ""}`}
            aria-label={item.label}
          >
            <p className="health-label">{item.to ? <Link to={item.to}>{label}</Link> : label}</p>
            <p className={`health-value${item.tone === "stop" ? " is-stop" : ""}`}>{item.value}</p>
            <p className="health-sub">{item.sub}</p>
            {item.bar && (
              <div aria-hidden="true">
                <StackedBar parts={item.bar} thin />
              </div>
            )}
          </section>
        );
      })}
    </div>
  );
}

const STAGE_FILL: Record<string, Fill> = {
  pool: "muted",
  open: "line",
  draft: "accent",
  manager: "warn",
  confirm: "accent",
  auth: "go",
  review: "accent",
  done: "muted",
  cancel: "stop",
};

// The pipeline in order, one bar each, so the stages can be compared at a glance.
function JobsByStage({ jobs }: { jobs: OpsDashboard["jobs_by_state"] }) {
  if (jobs.total === 0) return <p className="muted">There are no jobs yet.</p>;
  const items: BarItem[] = JOB_STATES.map((state) => ({
    key: state.key,
    label: state.label,
    value: jobs[state.key],
    text: String(jobs[state.key]),
    fill: STAGE_FILL[state.tone] ?? "line",
  }));
  return (
    <>
      <HBars items={items} compact />
      <p className="muted">Draft in progress includes approved drafts waiting for read-back.</p>
    </>
  );
}

const TECH_FILL: Record<TeamMember["state"], Fill> = {
  on_call: "go",
  waiting_on_manager: "warn",
  idle: "line",
};

// One bar for the whole team and one chip for each person. Five chips on a wide screen, three on
// a phone; the rest are one tap away.
function TechniciansNow({ rows }: { rows: OpsDashboard["technicians"] }) {
  const limit = useNarrow() ? 3 : 5;
  const [all, setAll] = useState(false);
  if (rows.length === 0) return <p className="muted">No technicians yet.</p>;
  const shown = all ? rows : rows.slice(0, limit);
  const count = (state: TeamMember["state"]) => rows.filter((row) => row.state === state).length;
  const parts: Part[] = [
    { label: "On a call", value: count("on_call"), fill: TECH_FILL.on_call },
    {
      label: "Waiting on a manager",
      value: count("waiting_on_manager"),
      fill: TECH_FILL.waiting_on_manager,
    },
    { label: "Idle", value: count("idle"), fill: TECH_FILL.idle },
  ];
  return (
    <>
      <StackedBar parts={parts} />
      <ul className="tech-chips" aria-label="Technicians">
        {shown.map((member) => {
          const state = stateLabel(member.state);
          return (
            <li key={member.id} className="tech-chip">
              <strong>{member.name}</strong>
              <Chip tone={state.tone}>{state.text}</Chip>
              <span className="tech-open tnum">
                {member.open_jobs} open
                <span className="pips" aria-hidden="true">
                  {Array.from({ length: Math.min(member.open_jobs, 8) }, (_, i) => (
                    <span key={i} className={`fill-${TECH_FILL[member.state]}`} />
                  ))}
                </span>
              </span>
            </li>
          );
        })}
      </ul>
      {rows.length > limit && (
        <div className="show-more">
          <button type="button" onClick={() => setAll((value) => !value)}>
            {all ? "Show fewer" : `Show all ${rows.length}`}
          </button>
        </div>
      )}
    </>
  );
}

// What needs the person, on one screen. How things are going is on the Insights tab.
export function OverviewTab({
  ops,
  loading,
  failed,
  deliveries = [],
  onRetry,
}: {
  ops: OpsDashboard | null;
  loading: boolean;
  failed: boolean;
  deliveries?: ErpDelivery[];
  onRetry(): void;
}) {
  const navigate = useNavigate();
  const words = useCopy().erpDelivery;
  if (loading) return <Skeleton lines={4} />;
  if (!ops) return failed ? <DashError onRetry={onRetry} /> : null;

  function go(to: NonNullable<AttentionItem["action"]>["to"]) {
    if (typeof to === "object") navigate(`/ops/jobs?job=${encodeURIComponent(to.job)}`);
    else if (to === "jobs") navigate("/ops/jobs");
    else navigate(to === "sync" ? `${INSIGHTS}#office-sync` : `${INSIGHTS}#stock-card`);
  }

  return (
    <div className="stack-lg">
      <HealthStrip ops={ops} />
      <div className="dash-grid two">
        <Widget id="attention-heading" title="Needs attention">
          <Attention items={attentionItems(ops, deliveries, words)} onAction={go} />
        </Widget>
        <Widget
          id="states-heading"
          title="Jobs by stage"
          aside={<span className="muted tnum">{ops.jobs_by_state.total} jobs</span>}
        >
          <JobsByStage jobs={ops.jobs_by_state} />
        </Widget>
      </div>
      <Widget
        id="techs-heading"
        title="Technicians now"
        aside={
          <Link className="muted-link" to="/ops/people">
            People
          </Link>
        }
      >
        <TechniciansNow rows={ops.technicians} />
      </Widget>
    </div>
  );
}
