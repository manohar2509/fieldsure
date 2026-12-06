import type { JobSummary } from "../../core/api";
import type { Copy } from "../../core/copy";
import { jobStatusKey, type JobStatusKey } from "../../core/techStage";
import { Chip, type Tone } from "../ui/Chip";
import { Icon } from "../ui/Icon";
import { SlaChip } from "./JobInfo";

const TONE: Record<JobStatusKey, Tone> = {
  none: "neutral",
  drafting: "info",
  waiting: "warn",
  approved: "ok",
  decide: "ok",
  saved: "ok",
};

// One job: the client, the equipment, and where the order stands, in words. A job that needs the
// technician carries a left edge as well, but the section it sits in already says so.
export function JobCard({
  job,
  copy,
  attention = false,
  nowMs,
  onOpen,
}: {
  job: JobSummary;
  copy: Copy;
  attention?: boolean;
  nowMs: number;
  onOpen(workOrderId: string): void;
}) {
  const key = jobStatusKey(job.phase);
  return (
    <button
      type="button"
      className={`job-card${attention ? " job-card-attention" : ""}`}
      aria-label={copy.home.openJob(job.client_name)}
      onClick={() => onOpen(job.work_order_id)}
    >
      <span className="job-card-main">
        <strong>{job.client_name}</strong>
        <span className="job-card-equipment">
          {job.serial_no} · {copy.jobNumber(job.work_order_id)}
        </span>
        <span className="job-card-symptom">{job.symptom ?? copy.jobInfo.noSymptom}</span>
        <span className="meta">
          <Chip tone={TONE[key]}>{copy.jobStatus[key]}</Chip>
          {job.waiting_for_part && <Chip tone="warn">{copy.partWaitTitle}</Chip>}
          {job.status === "open" && <SlaChip due={job.sla_due_at} copy={copy} now={nowMs} />}
        </span>
      </span>
      <span className="job-card-go" aria-hidden="true">
        <Icon name="forward" size={20} />
      </span>
    </button>
  );
}
