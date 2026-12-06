import type { TimelineEntry, TimelineKind } from "../core/api";
import { useCopy } from "../copy";
import { formatStamp } from "../core/jobInfo";
import { useResource } from "../hooks";
import { useServices } from "../services";
import { Chip, type Tone } from "./ui/Chip";

const TONE: Partial<Record<TimelineKind, Tone>> = {
  rejected: "stop",
  erp_failed: "stop",
  approved: "ok",
  erp_synced: "ok",
  invoice: "ok",
  completed: "ok",
};

// One plain-language history of the job, oldest first: who did what and when, from the server's
// timeline. The server already removes what this person may not see (the manager's note for Ops,
// the ERP error for the technician), so this component only draws what it is given. `compact`
// keeps the last few entries.
export function JobTimeline({
  workOrderId,
  tick,
  compact = false,
}: {
  workOrderId: string;
  tick: number;
  compact?: boolean;
}) {
  const services = useServices();
  const copy = useCopy().timeline;
  const loaded = useResource(
    services?.api.getJobTimeline ? `timeline:${workOrderId}` : null,
    () => services!.api.getJobTimeline!(workOrderId, "internal"),
    tick,
  );
  const all: TimelineEntry[] = loaded.data?.entries ?? [];
  const shown = compact ? all.slice(-6) : all;
  const headingId = `timeline-${workOrderId}${compact ? "-compact" : ""}`;
  const Heading = compact ? "h4" : "h3";
  return (
    <section className={compact ? "approval-section" : "card"} aria-labelledby={headingId}>
      <Heading id={headingId}>{copy.title}</Heading>
      {!loaded.data && !loaded.error && (
        <p className="muted" aria-busy="true">
          {copy.loading}
        </p>
      )}
      {loaded.error && !loaded.data && (
        <p className="error" role="alert">
          {copy.error}
        </p>
      )}
      {loaded.data && shown.length === 0 && <p className="muted">{copy.empty}</p>}
      {shown.length > 0 && (
        <ol className={compact ? "action-list tl-compact" : "action-list"}>
          {shown.map((entry) => (
            <li key={entry.id} className="action">
              <span className="trace-time">{formatStamp(entry.at) ?? ""}</span>
              <Chip tone={TONE[entry.kind] ?? "info"}>{copy.kinds[entry.kind]}</Chip>
              <span className="action-text">
                {entry.actor_name && <span>{copy.by(entry.actor_name)} </span>}
                {entry.kind === "details_edited" && <span>{entry.summary} </span>}
                {entry.refs.map((ref) => (
                  <code key={ref}>{ref} </code>
                ))}
                {entry.note && <q>{entry.note}</q>}
                {entry.error && <strong className="action-refusal"> {entry.error}</strong>}
              </span>
            </li>
          ))}
        </ol>
      )}
      {loaded.data?.truncated && <p className="muted">{copy.truncated}</p>}
    </section>
  );
}
