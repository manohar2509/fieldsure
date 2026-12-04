import type { DispatchWorkOrder, JobSummary } from "../../core/api";
import type { Copy } from "../../core/copy";
import { ActionBar } from "./ActionBar";
import { JobCard } from "./JobCards";

// Jobs the technician can still work on. Everything else is under the fold.
export const isOpenJob = (job: JobSummary) => job.status === "open";

export function HomeView({
  jobs,
  availableJobs,
  claimingId,
  claimError,
  copy,
  onOpen,
  onStart,
  onClaim,
}: {
  jobs: JobSummary[];
  availableJobs?: DispatchWorkOrder[];
  claimingId?: string | null;
  claimError?: string | null;
  copy: Copy;
  onOpen(workOrderId: string): void;
  onStart(workOrderId: string): void;
  onClaim?(workOrderId: string): void;
}) {
  const open = jobs.filter(isOpenJob);
  const past = jobs.filter((job) => !isOpenJob(job));
  const only = open.length === 1 ? open[0] : undefined;
  return (
    <>
      <div className="tech-scroll">
        <h2 className="section-label">{copy.homeTitle}</h2>
        {open.length === 0 && <p className="empty">{copy.noJobs}</p>}
        <ul className="job-cards">
          {open.map((job) => (
            <li key={job.work_order_id}>
              <JobCard job={job} copy={copy} onOpen={only ? undefined : onOpen} />
            </li>
          ))}
        </ul>
        {availableJobs && availableJobs.length > 0 && onClaim && (
          <section className="fold" aria-labelledby="pool-heading">
            <h3 id="pool-heading">Available to claim ({availableJobs.length})</h3>
            {claimError && (
              <p className="error" role="alert">
                {claimError}
              </p>
            )}
            <ul className="job-cards">
              {availableJobs.map((job) => (
                <li key={job.work_order_id} className="job-card">
                  <div className="job-card-head">
                    <strong>{job.client_name}</strong>
                    <span className="muted">
                      {job.work_order_id} · {job.serial_no} · {job.priority}
                    </span>
                  </div>
                  <button
                    type="button"
                    className="brand sm"
                    disabled={claimingId === job.work_order_id}
                    onClick={() => onClaim(job.work_order_id)}
                  >
                    {claimingId === job.work_order_id ? "Claiming…" : "Claim job"}
                  </button>
                </li>
              ))}
            </ul>
          </section>
        )}
        {past.length > 0 && (
          <details className="fold">
            <summary>{copy.pastJobs(past.length)}</summary>
            <ul className="job-cards">
              {past.map((job) => (
                <li key={job.work_order_id}>
                  <JobCard job={job} copy={copy} onOpen={onOpen} />
                </li>
              ))}
            </ul>
          </details>
        )}
      </div>
      {only && (
        <ActionBar>
          <button type="button" className="primary go" onClick={() => onStart(only.work_order_id)}>
            {copy.start}
          </button>
        </ActionBar>
      )}
    </>
  );
}
