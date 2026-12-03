import { useState } from "react";
import { DraftCard } from "../components/DraftCard";
import { JobList } from "../components/JobList";
import { toDraftModel } from "../core/draftModel";
import { useDraft, useJobs, useReloadTick } from "../hooks";

export function Manager() {
  const { tick } = useReloadTick();
  const jobs = useJobs(tick);
  const [chosen, setChosen] = useState<string | null>(null);
  const job = jobs.data?.find((j) => j.work_order_id === chosen) ?? null;
  const draft = useDraft(job?.draft_id, tick);

  return (
    <main className="two-column">
      <section>
        <h2>Jobs and drafts</h2>
        <p className="muted">Approving a draft is not available yet. This list is read only.</p>
        {jobs.error && (
          <p className="error" role="alert">
            {jobs.error}
          </p>
        )}
        {jobs.data && <JobList jobs={jobs.data} selectedId={chosen} onSelect={setChosen} />}
      </section>
      <section>
        {job && !job.draft_id && <p className="muted">{job.work_order_id} has no draft.</p>}
        {draft.error && (
          <p className="error" role="alert">
            {draft.error}
          </p>
        )}
        {draft.data && <DraftCard draft={toDraftModel(draft.data)} />}
      </section>
    </main>
  );
}
