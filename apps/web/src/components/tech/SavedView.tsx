import type { JobContext, ReceiptView } from "../../core/api";
import type { Copy } from "../../core/copy";
import type { DraftModel } from "../../core/draftModel";
import type { SourceKind } from "../../core/techStage";
import { Icon } from "../ui/Icon";
import { ActionBar } from "./ActionBar";
import { sourceText } from "./Basket";

function syncText(copy: Copy, receipt: ReceiptView | null): string {
  if (!receipt) return "";
  if (receipt.erp.status === "SYNCED") return copy.syncOk;
  if (receipt.erp.status === "FAILED") return copy.syncLate;
  return copy.syncPending;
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
        <p className="tick" aria-hidden="true">
          <Icon name="check" size={28} />
        </p>
        <h2 aria-live="polite">{cancel ? copy.cancelSavedTitle : copy.saved}</h2>
        <ul className="plain-list">
          {draft.lines.map((line) => {
            const from = line.warehouseId ? sourceText(copy, kinds[line.warehouseId]) : "";
            return (
              <li key={line.partId}>
                <strong>{line.name}</strong>
                {`: ${line.qtyText}`}
                {from && !cancel ? ` · ${from}` : ""}
              </li>
            );
          })}
        </ul>
        {cancel ? (
          <>
            <p>{copy.cancelLine(draft.totalShort)}</p>
            {stays.map((name) => (
              <p key={name}>{copy.partStays(name)}</p>
            ))}
          </>
        ) : (
          <>
            <p>{copy.customerTotal(draft.totalShort)}</p>
            <p className="muted">{copy.repairNotDone}</p>
            <p className="muted">{copy.sayCancel}</p>
          </>
        )}
        <p className="muted" role="status">
          {syncText(copy, receipt)}
        </p>
        <button type="button" onClick={onDetails}>
          {copy.details}
        </button>
      </div>
      <ActionBar>
        {!voiceActive && (
          <button type="button" onClick={onStart}>
            {copy.start}
          </button>
        )}
        <button type="button" className="primary go" onClick={onNext}>
          {copy.nextJob}
        </button>
      </ActionBar>
    </>
  );
}
