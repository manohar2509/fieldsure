import type { JobSummary } from "../core/api";
import { isPhase } from "../core/vocab";
import { PHASE_LABEL } from "../core/draftModel";

interface Props {
  jobs: JobSummary[];
  selectedId: string | null;
  onSelect(workOrderId: string): void;
}

export function JobList({ jobs, selectedId, onSelect }: Props) {
  if (jobs.length === 0) return <p className="muted">No jobs to show.</p>;
  return (
    <ul className="job-list" aria-label="Jobs">
      {jobs.map((job) => {
        const selected = job.work_order_id === selectedId;
        return (
          <li key={job.work_order_id}>
            <button
              type="button"
              className="job"
              aria-current={selected ? "true" : undefined}
              onClick={() => onSelect(job.work_order_id)}
            >
              <strong>{job.work_order_id}</strong>
              <span>
                {job.client_name} · {job.serial_no}
              </span>
              <span className="muted">
                {isPhase(job.phase) ? PHASE_LABEL[job.phase] : job.phase}
                {job.draft_version !== null && ` · v${job.draft_version}`}
              </span>
            </button>
          </li>
        );
      })}
    </ul>
  );
}
