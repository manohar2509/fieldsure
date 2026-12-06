import type { JobSummary } from "../../core/api";
import type { Copy } from "../../core/copy";
import { formatStamp, formatWindow, slaState, telHref } from "../../core/jobInfo";
import { Chip, type Tone } from "../ui/Chip";
import { Icon } from "../ui/Icon";

const SLA_TONE: Record<"ok" | "soon" | "late", Tone> = {
  ok: "neutral",
  soon: "warn",
  late: "stop",
};

// The due time as a chip: its words depend on how close it is.
export function SlaChip({
  due,
  copy,
  now,
}: {
  due: string | null | undefined;
  copy: Copy;
  now: number;
}) {
  const state = slaState(due, now);
  if (!state) return null;
  const word =
    state === "late"
      ? copy.jobInfo.dueLate
      : state === "soon"
        ? copy.jobInfo.dueSoon
        : copy.jobInfo.dueAt(formatStamp(due) ?? "");
  return <Chip tone={SLA_TONE[state]}>{word}</Chip>;
}

// What the technician needs to know before starting: the complaint, where, who to call, when.
// Read only. The one thing to do here is the call link.
export function JobInfo({
  job,
  copy,
  now,
  open = true,
}: {
  job: JobSummary;
  copy: Copy;
  now: number;
  // Open before the job is started; after that it folds to one line so the order has the room.
  open?: boolean;
}) {
  const site = [job.site_name, job.site_address].filter(Boolean).join(", ");
  const window = formatWindow(job.scheduled_from ?? null, job.scheduled_to ?? null);
  return (
    <details className="job-info" open={open}>
      <summary>
        <span className="job-info-text">
          <span className="job-info-title">{copy.jobInfo.symptomTitle}</span>
          <span className={`job-info-line${job.symptom ? " job-info-symptom" : " muted"}`}>
            {job.symptom ?? copy.jobInfo.noSymptom}
          </span>
        </span>
      </summary>
      <dl className="facts">
        {site && (
          <>
            <dt>{copy.jobInfo.siteTitle}</dt>
            <dd>{site}</dd>
          </>
        )}
        {window && (
          <>
            <dt>{copy.jobInfo.windowTitle}</dt>
            <dd>{window}</dd>
          </>
        )}
        {job.sla_due_at && (
          <>
            <dt>{copy.jobInfo.dueTitle}</dt>
            <dd>
              <SlaChip due={job.sla_due_at} copy={copy} now={now} />
            </dd>
          </>
        )}
      </dl>
      {job.contact_phone && (
        <a className="job-info-call" href={telHref(job.contact_phone)}>
          <Icon name="phone" size={18} />
          {job.contact_name ? copy.jobInfo.call(job.contact_name) : copy.jobInfo.callContact}
        </a>
      )}
    </details>
  );
}
