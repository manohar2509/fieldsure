import { useReducer, useState } from "react";
import { DraftCard } from "../components/DraftCard";
import { JobList } from "../components/JobList";
import { VoicePanel } from "../components/VoicePanel";
import { ReadbackCard } from "../components/ReadbackCard";
import { ReceiptPanel } from "../components/ReceiptPanel";
import { ReservationCard } from "../components/ReservationCard";
import type { UserAccount } from "../core/auth";
import { toDraftModel } from "../core/draftModel";
import { useDraft, useJobContext, useJobs, useReloadTick } from "../hooks";
import { useServices } from "../services";

export function Tech({
  user,
  onUserUpdated,
}: {
  user?: UserAccount;
  onUserUpdated?(user: UserAccount): void;
} = {}) {
  const api = useServices()?.api;
  const { tick, status } = useReloadTick();
  const [refresh, reload] = useReducer((n: number) => n + 1, 0);
  const jobs = useJobs(tick + refresh);
  const [chosen, setChosen] = useState<string | null>(null);
  const firstJob = jobs.data?.find((job) => job.status === "open") ?? jobs.data?.[0];
  // Choose an open job once. Keep it selected after authorisation so its receipt stays visible.
  if (chosen === null && firstJob) {
    setChosen(firstJob.work_order_id);
  }
  const selectedId = chosen ?? firstJob?.work_order_id ?? null;
  const job = jobs.data?.find((j) => j.work_order_id === selectedId) ?? null;
  const draft = useDraft(job?.draft_id, tick + refresh);
  const context = useJobContext(job?.work_order_id ?? null, tick + refresh);
  const model = draft.data ? toDraftModel(draft.data) : null;

  return (
    <main className="tech">
      <div className="tech-header">
        <h2>My jobs</h2>
        {user && api?.updatePreferences && (
          <label className="lang-picker">
            Voice language{" "}
            <select
              aria-label="Voice language"
              value={user.language}
              onChange={(e) => {
                const language = e.target.value;
                void api.updatePreferences?.({ language }).then((updated) => {
                  onUserUpdated?.(updated);
                });
              }}
            >
              <option value="hi-en">Hinglish (hi-en)</option>
              <option value="te-en">Telugu-English (te-en)</option>
              <option value="en">English (en)</option>
            </select>
          </label>
        )}
      </div>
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
          {context.error && (
            <p className="error" role="alert">
              {context.error}
            </p>
          )}
          {context.data && !context.error && <ReservationCard context={context.data} />}
          {draft.data && (
            <ReadbackCard
              key={`${draft.data.draft_id}:${draft.data.version}:${draft.data.confirmation?.expires_at ?? "none"}`}
              draft={draft.data}
              connected={status === "open" && !draft.error}
              onConfirmed={reload}
            />
          )}
          {draft.data?.phase === "COMMITTED" && (
            <ReceiptPanel operationId={`OP-${draft.data.draft_id}`} tick={tick + refresh} />
          )}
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
