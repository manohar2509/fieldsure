import type { JobContext, ReceiptView } from "../../core/api";
import type { Copy } from "../../core/copy";
import type { DraftModel } from "../../core/draftModel";
import { waitingRange } from "../../core/techStage";
import type { SourceKind, WaitingPart } from "../../core/techStage";
import { Icon } from "../ui/Icon";
import { ActionBar } from "./ActionBar";
import { Basket } from "./Basket";

type StepTone = "done" | "run" | "late";

function syncStep(
  copy: Copy,
  receipt: ReceiptView | null,
): { text: string; tone: StepTone } | null {
  if (!receipt) return null;
  if (receipt.erp.status === "SYNCED") return { text: copy.syncOk, tone: "done" };
  if (receipt.erp.status === "FAILED") {
    // A refused authorisation means the part is not held, which is more than a late update.
    return receipt.outcome === "REPAIR_AUTHORISED"
      ? { text: copy.syncRefused, tone: "late" }
      : { text: copy.syncLate, tone: "late" };
  }
  return { text: copy.syncPending, tone: "run" };
}

const STEP_ICON = { done: "check", run: "clock", late: "warning" } as const;

// What the server did after the confirmation, as rows: saved, stock reserved, office updated.
// Rows are only ever added. The office row is the one that can still change.
function ReceiptSteps({
  copy,
  receipt,
  cancel,
}: {
  copy: Copy;
  receipt: ReceiptView | null;
  cancel: boolean;
}) {
  const sync = syncStep(copy, receipt);
  const savedAt = receipt
    ? new Date(receipt.committed_at).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })
    : "";
  const rows: { text: string; tone: StepTone }[] = [
    { text: savedAt ? copy.job.stepSaved(savedAt) : copy.confirmSaved, tone: "done" },
    ...(cancel ? [] : [{ text: copy.job.stepStock, tone: "done" as const }]),
    ...(sync ? [sync] : []),
  ];
  return (
    <section aria-labelledby="receipt-title">
      <p className="lbl" id="receipt-title">
        {copy.job.receiptTitle}
      </p>
      <ol className="steps" role="status">
        {rows.map((row) => (
          <li key={row.text} className={`step step-${row.tone}`}>
            <span className="step-icon" aria-hidden="true">
              <Icon name={STEP_ICON[row.tone]} size={18} />
            </span>
            {row.text}
          </li>
        ))}
      </ol>
    </section>
  );
}

// After the server saved the order or the cancellation. The receipt number, the office sync and
// the reserved balances are one tap away under Details.
export function SavedView({
  draft,
  context,
  receipt,
  kinds,
  copy,
  voiceActive,
  collect,
  waiting,
  onNext,
  onStart,
  onDetails,
}: {
  draft: DraftModel;
  context: JobContext | null;
  receipt: ReceiptView | null;
  kinds: Record<string, SourceKind>;
  copy: Copy;
  voiceActive: boolean;
  // Depot parts still to collect, with the tap. The server moves them; nothing is claimed early.
  collect?: { parts: string[]; busy: boolean; error: boolean; onCollect(): void };
  // Procurement parts that have not arrived. Only the office can mark them received.
  waiting?: WaitingPart[];
  onNext(): void;
  onStart(): void;
  onDetails(): void;
}) {
  const cancel = draft.kind === "cancel";
  const stays = (context?.reservation_lines ?? [])
    .filter((line) => line.remaining_qty - line.dispatched_qty > 0)
    .map((line) => line.name)
    .filter((name) => !draft.lines.some((l) => l.name === name));
  return (
    <>
      <div className="tech-scroll saved">
        <section className="saved-status" aria-live="polite">
          <span className="saved-status-icon" aria-hidden="true">
            <Icon name="check" size={22} />
          </span>
          <div>
            <h2>{cancel ? copy.cancelSavedTitle : copy.saved}</h2>
            {receipt && (
              <p>
                {`${copy.savedAt} ${new Date(receipt.committed_at).toLocaleTimeString([], {
                  hour: "2-digit",
                  minute: "2-digit",
                })}`}
              </p>
            )}
          </div>
        </section>
        <Basket draft={draft} kinds={kinds} copy={copy} />
        {cancel ? (
          <>
            {stays.map((name) => (
              <p key={name}>{copy.partStays(name)}</p>
            ))}
          </>
        ) : (
          <section className="saved-next" aria-label={copy.repairNotDone}>
            <strong>{copy.repairNotDone}</strong>
            <span>{copy.savedLead}</span>
          </section>
        )}
        <div className="saved-process">
          {collect && collect.parts.length > 0 && (
            <p className="notice" role="status">
              {copy.collectLine(collect.parts.join(", "))}
            </p>
          )}
          {waiting && waiting.length > 0 && (
            <p className="notice" role="status">
              <strong>{copy.partWaitTitle}. </strong>
              {copy.partWaitLine(
                waiting.map((part) => part.name).join(", "),
                waitingRange(waiting)
                  ? copy.partWaitDays(waitingRange(waiting)!.min, waitingRange(waiting)!.max)
                  : "",
              )}
            </p>
          )}
          {collect?.error && (
            <p className="banner" role="alert">
              {copy.collectFailed}
            </p>
          )}
          <ReceiptSteps copy={copy} receipt={receipt} cancel={cancel} />
        </div>
        <button type="button" className="details-link" onClick={onDetails}>
          {copy.details}
        </button>
      </div>
      <ActionBar>
        {collect && collect.parts.length > 0 && (
          <button
            type="button"
            className="primary go"
            disabled={collect.busy}
            onClick={collect.onCollect}
          >
            {copy.collectButton}
          </button>
        )}
        <button
          type="button"
          className={collect && collect.parts.length > 0 ? undefined : "primary go"}
          onClick={onNext}
        >
          {copy.nextJob}
        </button>
        {!voiceActive && !(collect && collect.parts.length > 0) && (
          <button type="button" className="continue-repair outlined-quiet" onClick={onStart}>
            {copy.continueRepair}
          </button>
        )}
      </ActionBar>
    </>
  );
}
