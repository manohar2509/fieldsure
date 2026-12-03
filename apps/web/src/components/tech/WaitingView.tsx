import { useEffect, useState } from "react";
import type { Copy } from "../../core/copy";
import type { DraftModel } from "../../core/draftModel";

const LONG_WAIT_S = 120;

// Server finding codes mapped to fixed wording. No free text from the model is ever shown.
function reasons(copy: Copy, codes: string[]): string[] {
  const out: string[] = [];
  if (codes.includes("REPEAT_REPAIR")) out.push(copy.reasonRepeat);
  if (codes.includes("TECH_CAP_EXCEEDED")) out.push(copy.reasonTechCap);
  if (codes.includes("CLIENT_CAP_EXCEEDED")) out.push(copy.reasonClientCap);
  return out;
}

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
  const why = reasons(copy, draft.findingCodes);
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
        ◔
      </p>
      <h2 role="status">{copy.waitingTitle}</h2>
      <p className="timer" aria-hidden="true">
        {copy.elapsed(Math.floor(seconds / 60), seconds % 60)}
      </p>
      {why.length > 0 && (
        <ul className="reasons">
          {why.map((line) => (
            <li key={line}>{line}</li>
          ))}
        </ul>
      )}
      <p>{copy.total(draft.totalShort)}</p>
      {seconds >= LONG_WAIT_S && <p className="muted">{copy.waitingLong}</p>}
      <p className="muted">{copy.waitingTell}</p>
      <p className="muted">{copy.waitingFree}</p>
    </div>
  );
}
