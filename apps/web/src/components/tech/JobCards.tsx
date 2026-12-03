import type { JobSummary } from "../../core/api";
import type { Copy } from "../../core/copy";
import { jobStatusKey } from "../../core/techStage";
import { Chip, type Tone } from "../ui/Chip";

const ATTENTION: Tone = "warn";

export function JobCard({
  job,
  copy,
  onOpen,
}: {
  job: JobSummary;
  copy: Copy;
  onOpen?(workOrderId: string): void;
}) {
  const body = (
    <>
      <strong>{job.client_name}</strong>
      <span>{job.serial_no}</span>
      <span className="meta">
        <span>{copy.jobNumber(job.work_order_id)}</span>
        <Chip tone={job.status === "open" ? ATTENTION : "neutral"}>
          {copy.jobStatus[jobStatusKey(job.phase)]}
        </Chip>
      </span>
    </>
  );
  return onOpen ? (
    <button type="button" className="job-card" onClick={() => onOpen(job.work_order_id)}>
      {body}
    </button>
  ) : (
    <div className="job-card">{body}</div>
  );
}
