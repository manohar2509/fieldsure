import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { ageLabel, type OpsDashboard } from "../../core/dashboard";
import { seconds } from "../../core/latency";
import { attentionItems, WAITING_LATE_SECONDS, type AttentionItem } from "../../core/opsModel";
import { DashError, Widget } from "../dash/StatTile";
import { EmptyState } from "../ui/EmptyState";
import { Icon } from "../ui/Icon";
import { Skeleton } from "../ui/Skeleton";
import { useNarrow } from "../ui/useNarrow";
import {
  Cancellations,
  ClientValues,
  ErpSync,
  JobStates,
  Repeats,
  StockRisk,
  Technicians,
  VoiceHealth,
} from "./OpsFigures";

function scrollToCard(id: string) {
  requestAnimationFrame(() =>
    document.getElementById(id)?.scrollIntoView?.({ behavior: "smooth", block: "start" }),
  );
}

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
  // The label is the link: it covers the whole item. A figure with nowhere to go has no link.
  link?: { to: string } | { scroll: string };
}

function healthItems(ops: OpsDashboard): HealthItem[] {
  const waiting = ops.waiting_on_manager;
  const latency = ops.voice.reply_latency_24h;
  const erpFailed = ops.erp.failed > 0;
  return [
    {
      key: "waiting",
      label: "Waiting on a manager",
      value: waiting.count,
      sub:
        waiting.count === 0 ? "Nothing is waiting" : `Oldest ${ageLabel(waiting.oldest_seconds)}`,
      tone: (waiting.oldest_seconds ?? 0) > WAITING_LATE_SECONDS ? "warn" : "plain",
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
      link: erpFailed ? { scroll: "office-sync" } : undefined,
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
      link: { scroll: "voice" },
    },
    {
      key: "pool",
      label: "Open pool",
      value: ops.pool.count,
      sub:
        ops.pool.count === 0 ? "Nothing unclaimed" : `Oldest ${ageLabel(ops.pool.oldest_seconds)}`,
      tone: ops.pool.count > 0 ? "warn" : "plain",
      link: ops.pool.count > 0 ? { to: "/ops/jobs" } : undefined,
    },
  ];
}

// Four quiet figures in one row. The detail and the actions are in the cards below, so these only
// say how things stand and, where there is somewhere to go, take the person there.
function HealthStrip({ ops, onScroll }: { ops: OpsDashboard; onScroll(id: string): void }) {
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
            className={`health-item${item.link ? " has-link" : ""}`}
            aria-label={item.label}
          >
            <p className="health-label">
              {item.link && "to" in item.link ? (
                <Link to={item.link.to}>{label}</Link>
              ) : item.link ? (
                <a
                  href={`#${item.link.scroll}`}
                  onClick={(event) => {
                    event.preventDefault();
                    onScroll(item.link && "scroll" in item.link ? item.link.scroll : "");
                  }}
                >
                  {label}
                </a>
              ) : (
                label
              )}
            </p>
            <p className={`health-value${item.tone === "stop" ? " is-stop" : ""}`}>{item.value}</p>
            <p className="health-sub">{item.sub}</p>
          </section>
        );
      })}
    </div>
  );
}

// Five rows on a wide screen, three cards on a phone. The rest are one tap away.
function TechniciansNow({ rows }: { rows: OpsDashboard["technicians"] }) {
  const limit = useNarrow() ? 3 : 5;
  const [all, setAll] = useState(false);
  const shown = all ? rows : rows.slice(0, limit);
  return (
    <>
      <Technicians rows={shown} />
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

export function OverviewTab({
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
  const navigate = useNavigate();
  const [moreOpen, setMoreOpen] = useState(false);
  if (loading) return <Skeleton lines={4} />;
  if (!ops) return failed ? <DashError onRetry={onRetry} /> : null;

  // The reference cards are folded. Anything that points at one opens the fold first.
  const folded = new Set(["voice", "stock-card"]);
  function scrollTo(id: string) {
    if (folded.has(id)) setMoreOpen(true);
    scrollToCard(id);
  }
  function go(to: "jobs" | "sync" | "watch") {
    if (to === "jobs") navigate("/ops/jobs");
    else if (to === "sync") scrollTo("office-sync");
    else scrollTo("stock-card");
  }

  const updatesNeedLook = ops.erp.failed > 0 || ops.erp.pending > 0;

  return (
    <div className="stack-lg">
      <HealthStrip ops={ops} onScroll={scrollTo} />
      <div className="dash-grid two">
        <Widget id="attention-heading" title="Needs attention">
          <Attention items={attentionItems(ops)} onAction={go} />
        </Widget>
        <Widget
          id="states-heading"
          title="Jobs by state"
          aside={<span className="muted tnum">{ops.jobs_by_state.total} jobs</span>}
        >
          <JobStates jobs={ops.jobs_by_state} />
          <p className="muted">Draft in progress includes approved drafts waiting for read-back.</p>
        </Widget>
      </div>
      <div className={updatesNeedLook ? "dash-grid two" : "dash-grid"}>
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
        {updatesNeedLook && (
          <div id="office-sync" className="anchor">
            <Widget id="erp-heading" title="Office system updates">
              <ErpSync erp={ops.erp} />
            </Widget>
          </div>
        )}
      </div>
      <details
        id="more"
        className="fold anchor"
        open={moreOpen}
        onToggle={(event) => setMoreOpen(event.currentTarget.open)}
      >
        <summary>
          More figures: voice, stock, repeat repairs, cancellations, value by client
        </summary>
        <div className="dash-grid even">
          <div id="voice" className="anchor">
            <Widget id="voice-heading" title="Voice health">
              <VoiceHealth voice={ops.voice} />
            </Widget>
          </div>
          <div id="stock-card" className="anchor">
            <Widget id="stock-heading" title="Stock that cannot serve a request">
              <StockRisk rows={ops.stock_risk} />
            </Widget>
          </div>
          <Widget id="repeats-heading" title="Repeat repairs, 90 days">
            <Repeats rows={ops.repeats} />
          </Widget>
          <Widget id="cancel-heading" title="Cancellations, 7 days">
            <Cancellations data={ops.cancellations_7d} />
          </Widget>
          <Widget id="value-heading" title="Authorised value by client, 30 days">
            <ClientValues rows={ops.value_by_client_30d} />
          </Widget>
        </div>
      </details>
    </div>
  );
}
