import type { Copy } from "../../core/copy";
import type { DraftModel } from "../../core/draftModel";
import { techReason } from "../../core/reasons";
import type { SourceKind } from "../../core/techStage";
import { Icon } from "../ui/Icon";
import { Basket } from "./Basket";

const LONG_WAIT_S = 120;

// While the manager decides. `seconds` counts from when this screen appeared, on this phone's
// clock: the server sends no request time to the technician. It never fades and never goes away
// until the server moves the draft on.
export function WaitingView({
  draft,
  copy,
  kinds = {},
  seconds,
  onOtherJob,
}: {
  draft: DraftModel;
  copy: Copy;
  kinds?: Record<string, SourceKind>;
  seconds: number;
  onOtherJob?(): void;
}) {
  const elapsedText = copy.elapsed(Math.floor(seconds / 60), seconds % 60);
  const why = [...new Set(draft.findingCodes.flatMap((code) => techReason(copy, code) ?? []))];
  return (
    <div className="tech-scroll waiting" data-never-fade="true">
      {draft.voidedApproval && (
        <div className="banner" role="status">
          <strong>
            <span aria-hidden="true">⚠ </span>
            {copy.approvalChanged}
          </strong>
          <p>{copy.approvalVoid}</p>
        </div>
      )}
      <p className="waiting-icon" aria-hidden="true">
        <Icon name="clock" size={28} />
      </p>
      <p className="needs-human">
        <strong>{copy.needsHumanTitle}</strong>
        <span className="muted">{copy.needsHumanWho}</span>
      </p>
      <h2 className="visually-hidden">{copy.waitingTitle}</h2>
      <p className="timer visually-hidden" aria-label={copy.needsHumanWaiting(elapsedText)}>
        {elapsedText}
      </p>
      {why.length > 0 && (
        <div className="attn waiting-why">
          <h3>
            <Icon name="alert" size={18} />
            {copy.approvalBecause}
          </h3>
          <ul>
            {why.map((line) => (
              <li key={line}>{line}</li>
            ))}
          </ul>
        </div>
      )}
      <Basket draft={draft} kinds={kinds} copy={copy} announce={false} />
      {seconds >= LONG_WAIT_S && (
        <p className="notice notice-warn">
          <strong>{copy.waitingLong}</strong>
        </p>
      )}
      <p className="muted">{copy.waitingTell}</p>
      <p className="muted">{copy.waitingFree}</p>
      {onOtherJob && (
        <button type="button" onClick={onOtherJob}>
          {copy.job.otherJob}
        </button>
      )}
    </div>
  );
}
