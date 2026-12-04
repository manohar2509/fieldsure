import { useEffect, useState } from "react";
import type { Copy } from "../../core/copy";
import type { DraftModel } from "../../core/draftModel";
import { techReason } from "../../core/reasons";
import { Icon } from "../ui/Icon";

const LONG_WAIT_S = 120;

// While the manager decides. The elapsed time counts from when this screen appeared, on this
// phone's clock: the server sends no request time to the technician.
export function WaitingView({ draft, copy }: { draft: DraftModel; copy: Copy }) {
  const [since] = useState(Date.now);
  const [now, setNow] = useState(Date.now);
  useEffect(() => {
    const timer = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(timer);
  }, []);
  const seconds = Math.max(0, Math.floor((now - since) / 1000));
  const elapsedText = copy.elapsed(Math.floor(seconds / 60), seconds % 60);
  const why = [...new Set(draft.findingCodes.flatMap((code) => techReason(copy, code) ?? []))];
  return (
    <div className="tech-scroll waiting">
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
      <h2 aria-live="polite">{copy.waitingTitle}</h2>
      <p className="timer" aria-label={copy.needsHumanWaiting(elapsedText)}>
        {elapsedText}
      </p>
      {why.length > 0 && (
        <ul className="reasons">
          {why.map((line) => (
            <li key={line}>{line}</li>
          ))}
        </ul>
      )}
      <p className="money">{copy.total(draft.totalShort)}</p>
      {seconds >= LONG_WAIT_S && <p className="muted">{copy.waitingLong}</p>}
      <p className="muted">{copy.waitingTell}</p>
      <p className="muted">{copy.waitingFree}</p>
    </div>
  );
}
