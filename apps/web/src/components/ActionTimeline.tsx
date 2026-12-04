import { kindLabel, refusalLine, tone } from "../core/actionView";
import type { AgentAction } from "../core/api";
import { clock } from "../core/trace";
import { useResource } from "../hooks";
import { useServices } from "../services";
import { Chip } from "./ui/Chip";

// What the agent did on one work order, in order and with times: what it heard, each tool call,
// each decision the server made (and why a refusal happened), each human step, the confirmation,
// the save and the office system. `compact` keeps the last few rows for the manager's card.
export function ActionTimeline({
  workOrderId,
  tick,
  compact = false,
  title = "What the agent did",
}: {
  workOrderId: string;
  tick: number;
  compact?: boolean;
  title?: string;
}) {
  const services = useServices();
  const loaded = useResource<AgentAction[]>(
    services?.api.getJobActions ? `actions:${workOrderId}` : null,
    () => services!.api.getJobActions!(workOrderId),
    tick,
  );
  const rows = loaded.data ?? [];
  const shown = compact ? rows.slice(-5) : rows;
  const headingId = `actions-${workOrderId}${compact ? "-compact" : ""}`;
  return (
    <section className={compact ? "approval-section" : "card"} aria-labelledby={headingId}>
      {compact ? <h4 id={headingId}>{title}</h4> : <h3 id={headingId}>{title}</h3>}
      {loaded.error && rows.length === 0 && (
        <p className="error" role="alert">
          {loaded.error}
        </p>
      )}
      {shown.length === 0 && !loaded.error && <p className="muted">Nothing recorded yet.</p>}
      {shown.length > 0 && (
        <ol className="action-list">
          {shown.map((row) => {
            const refused = refusalLine(row);
            return (
              <li key={row.seq} className={`action action-${row.outcome}`}>
                <span className="trace-time">{row.at ? clock(row.at) : ""}</span>
                <Chip tone={tone(row)}>{kindLabel(row)}</Chip>
                <span className="action-text">
                  {row.summary}
                  {refused && <strong className="action-refusal"> {refused}</strong>}
                </span>
              </li>
            );
          })}
        </ol>
      )}
    </section>
  );
}
