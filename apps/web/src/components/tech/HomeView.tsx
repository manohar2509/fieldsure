import type { JobSummary } from "../../core/api";
import type { Copy } from "../../core/copy";
import { ActionBar } from "./ActionBar";
import { JobCard } from "./JobCards";

// Jobs the technician can still work on. Everything else is under the fold.
export const isOpenJob = (job: JobSummary) => job.status === "open";

export function HomeView({
  jobs,
  copy,
  onOpen,
  onStart,
}: {
  jobs: JobSummary[];
  copy: Copy;
  onOpen(workOrderId: string): void;
  onStart(workOrderId: string): void;
}) {
  const open = jobs.filter(isOpenJob);
  const past = jobs.filter((job) => !isOpenJob(job));
  const only = open.length === 1 ? open[0] : undefined;
  return (
    <>
      <div className="tech-scroll">
        <h2>{copy.homeTitle}</h2>
        {open.length === 0 && <p className="empty">{copy.noJobs}</p>}
        <ul className="job-cards">
          {open.map((job) => (
            <li key={job.work_order_id}>
              <JobCard job={job} copy={copy} onOpen={only ? undefined : onOpen} />
            </li>
          ))}
        </ul>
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
