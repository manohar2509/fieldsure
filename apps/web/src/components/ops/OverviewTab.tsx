import { useState, type ReactNode } from "react";
import { Link, useNavigate } from "react-router-dom";
import { ageLabel, type OpsDashboard } from "../../core/dashboard";
import { seconds } from "../../core/latency";
import { attentionItems, WAITING_LATE_SECONDS, type AttentionItem } from "../../core/opsModel";
import { DashError, StatTile, Widget } from "../dash/StatTile";
import { EmptyState } from "../ui/EmptyState";
import { Icon } from "../ui/Icon";
import { Skeleton } from "../ui/Skeleton";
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

function Tiles({ ops, onRetry }: { ops: OpsDashboard; onRetry(): void }) {
  const erpProblem = ops.erp.failed > 0;
  const waitingOld = (ops.waiting_on_manager.oldest_seconds ?? 0) > WAITING_LATE_SECONDS;
  const latency = ops.voice.reply_latency_24h;
  const anchor = (id: string, text: string): ReactNode => (
    <a
      href={`#${id}`}
      onClick={(event) => {
        event.preventDefault();
        scrollToCard(id);
      }}
    >
      {text}
    </a>
  );
  return (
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
        action={erpProblem ? anchor("office-sync", "See failed updates") : undefined}
        onRetry={onRetry}
      />
      <StatTile
        label="Voice sessions open"
        value={ops.voice.open_sessions}
        sub={
          latency.samples === 0 || latency.p50_ms === null
            ? `${ops.voice.reconnects_24h} reconnects in 24 hours`
            : `Reply time ${seconds(latency.p50_ms)}, ${ops.voice.reconnects_24h} reconnects in 24 hours`
        }
        action={anchor("voice", "Voice details")}
        onRetry={onRetry}
      />
      <StatTile
        label="Open pool"
        tone={ops.pool.count > 0 ? "warn" : "plain"}
        value={ops.pool.count}
        sub={
          ops.pool.count === 0 ? "Nothing unclaimed" : `Oldest ${ageLabel(ops.pool.oldest_seconds)}`
        }
        action={ops.pool.count > 0 ? <Link to="/ops/jobs">Assign jobs</Link> : undefined}
        onRetry={onRetry}
      />
    </div>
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
  const [watchOpen, setWatchOpen] = useState(false);
  if (loading) return <Skeleton lines={4} />;
  if (!ops) return failed ? <DashError onRetry={onRetry} /> : null;

  function go(to: "jobs" | "sync" | "watch") {
    if (to === "jobs") navigate("/ops/jobs");
    else if (to === "sync") scrollToCard("office-sync");
    else {
      setWatchOpen(true);
      scrollToCard("watch");
    }
  }

  return (
    <div className="stack-lg">
      <Tiles ops={ops} onRetry={onRetry} />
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
      <div className="dash-grid even">
        <Widget id="techs-heading" title="Technicians now">
          <Technicians rows={ops.technicians} />
        </Widget>
        <div id="office-sync" className="anchor">
          <Widget id="erp-heading" title="Office system updates">
            <ErpSync erp={ops.erp} />
          </Widget>
        </div>
      </div>
      <div id="voice" className="anchor">
        <Widget id="voice-heading" title="Voice health">
          <VoiceHealth voice={ops.voice} />
        </Widget>
      </div>
      <details
        id="watch"
        className="fold anchor"
        open={watchOpen}
        onToggle={(event) => setWatchOpen(event.currentTarget.open)}
      >
        <summary>Watch: stock, repeat repairs, cancellations, value by client</summary>
        <div className="dash-grid even">
          <Widget id="stock-heading" title="Stock that cannot serve a request">
            <StockRisk rows={ops.stock_risk} />
          </Widget>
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
