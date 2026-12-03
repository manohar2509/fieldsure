import type { JobSummary } from "../../core/api";
import type { Copy } from "../../core/copy";
import { jobStatusKey } from "../../core/techStage";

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
      <span className="muted">
        {copy.jobNumber(job.work_order_id)} · {copy.jobStatus[jobStatusKey(job.phase)]}
      </span>
    </>
  );
  return onOpen ? (
    <button type="button" className="job-card secondary" onClick={() => onOpen(job.work_order_id)}>
      {body}
    </button>
  ) : (
    <div className="job-card">{body}</div>
  );
}
