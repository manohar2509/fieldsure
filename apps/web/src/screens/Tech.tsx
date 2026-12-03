import { useState } from "react";
import { DraftCard } from "../components/DraftCard";
import { JobList } from "../components/JobList";
import { VoicePanel } from "../components/VoicePanel";
import { toDraftModel } from "../core/draftModel";
import { useDraft, useJobs, useReloadTick } from "../hooks";

export function Tech() {
  const { tick, status } = useReloadTick();
  const jobs = useJobs(tick);
  const [chosen, setChosen] = useState<string | null>(null);
  const selectedId = chosen ?? jobs.data?.[0]?.work_order_id ?? null;
  const job = jobs.data?.find((j) => j.work_order_id === selectedId) ?? null;
  const draft = useDraft(job?.draft_id, tick);
  const model = draft.data ? toDraftModel(draft.data) : null;

  return (
    <main className="tech">
      <h2>My jobs</h2>
      {status === "closed" && <p className="error">Live updates are off. Trying to reconnect.</p>}
      {jobs.error && (
        <p className="error" role="alert">
          {jobs.error}
        </p>
      )}
      {jobs.data && <JobList jobs={jobs.data} selectedId={selectedId} onSelect={setChosen} />}
      {job && (
        <>
          <h2>
            {job.work_order_id} · {job.client_name}
          </h2>
          <p className="muted">Asset {job.serial_no}</p>
          <VoicePanel key={job.work_order_id} workOrderId={job.work_order_id} draft={model} />
          {draft.error && (
            <p className="error" role="alert">
              {draft.error}
            </p>
          )}
          {model ? (
            <DraftCard draft={model} />
          ) : (
            !draft.error && (
              <p className="muted">
                {job.draft_id ? "Loading the draft." : "No draft yet. Say what you need."}
              </p>
            )
          )}
        </>
      )}
    </main>
  );
}
