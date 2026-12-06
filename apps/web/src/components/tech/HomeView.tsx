import { useState } from "react";
import type { DispatchWorkOrder, JobSummary } from "../../core/api";
import type { Copy } from "../../core/copy";
import { ATTENTION_PHASES } from "../../core/techStage";
import { EmptyState } from "../ui/EmptyState";
import { Chip } from "../ui/Chip";
import { ActionBar } from "./ActionBar";
import { JobCard } from "./JobCards";

// Jobs the technician can still work on. Everything else is under the fold.
export const isOpenJob = (job: JobSummary) => job.status === "open";

const needsTechnician = (job: JobSummary) => ATTENTION_PHASES.includes(job.phase);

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
  const [nowMs] = useState(Date.now);
  const open = jobs.filter(isOpenJob);
  const now = open.filter(needsTechnician);
  const rest = open.filter((job) => !needsTechnician(job));
  const past = jobs.filter((job) => !isOpenJob(job));
  const only = open.length === 1 ? open[0] : undefined;
  const pool = availableJobs ?? [];
  return (
    <>
      <div className="tech-scroll">
        {open.length === 0 && (
          <EmptyState icon="inbox" title={copy.home.noJobsTitle}>
            {copy.home.noJobsNext}
          </EmptyState>
        )}
        {now.length > 0 && (
          <section aria-labelledby="now-heading" className="job-section">
            <h2 id="now-heading" className="section-label section-now">
              {copy.home.needsNow}
            </h2>
            <ul className="job-cards">
              {now.map((job) => (
                <li key={job.work_order_id}>
                  <JobCard job={job} copy={copy} attention nowMs={nowMs} onOpen={onOpen} />
                </li>
              ))}
            </ul>
          </section>
        )}
        {rest.length > 0 && (
          <section aria-labelledby="rest-heading" className="job-section">
            <h2 id="rest-heading" className="section-label">
              {now.length > 0 ? copy.otherJobs(rest.length) : copy.homeTitle}
            </h2>
            <ul className="job-cards">
              {rest.map((job) => (
                <li key={job.work_order_id}>
                  <JobCard job={job} copy={copy} nowMs={nowMs} onOpen={onOpen} />
                </li>
              ))}
            </ul>
          </section>
        )}
        {pool.length > 0 && onClaim && (
          <section aria-labelledby="pool-heading" className="job-section pool">
            <h2 id="pool-heading" className="section-label">
              {copy.home.claimTitle(pool.length)}
            </h2>
            <p className="muted">{copy.home.claimHint}</p>
            {claimError && (
              <p className="error" role="alert">
                {copy.home.claimFailed}
              </p>
            )}
            <ul className="job-cards">
              {pool.map((job) => (
                <li key={job.work_order_id} className="pool-card">
                  <span className="pool-main">
                    <strong>{job.client_name}</strong>
                    <span className="job-card-equipment">
                      {job.serial_no} · {copy.jobNumber(job.work_order_id)}
                    </span>
                    <span className="job-card-symptom">
                      {job.symptom ?? copy.jobInfo.noSymptom}
                    </span>
                    <Chip
                      tone={
                        job.priority === "urgent" || job.priority === "high" ? "warn" : "neutral"
                      }
                    >
                      {copy.home.priority[job.priority]}
                    </Chip>
                  </span>
                  <button
                    type="button"
                    disabled={claimingId === job.work_order_id}
                    onClick={() => onClaim(job.work_order_id)}
                  >
                    {claimingId === job.work_order_id ? copy.home.claiming : copy.home.claim}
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
                  <JobCard job={job} copy={copy} nowMs={nowMs} onOpen={onOpen} />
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
