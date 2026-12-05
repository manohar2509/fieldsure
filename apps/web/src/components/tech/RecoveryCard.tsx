import type { Copy } from "../../core/copy";
import type { ErrorKind } from "../../voice/voiceState";
import { Icon } from "../ui/Icon";

// What went wrong with the voice, what is safe, and what to do, in the user's language. The one
// action is the START button in the action bar, so there is nothing else to look for.
export function RecoveryCard({ kind, copy }: { kind: ErrorKind | "gaveUp"; copy: Copy }) {
  const title = copy.job.failTitle[kind === "gaveUp" ? "network" : kind];
  const body = kind === "gaveUp" ? copy.reconnectFailed : copy.micFix[kind];
  return (
    <div className="notice notice-stop recovery" role="alert" data-never-fade="true">
      <span className="notice-icon" aria-hidden="true">
        <Icon name="warning" size={22} />
      </span>
      <div>
        <strong>{title}</strong>
        <p>{body}</p>
        <p className="muted">{copy.job.workSafe}</p>
      </div>
    </div>
  );
}

// The session stopped on purpose: the server paused it after silence or a spoken "pause", or it
// ended. The microphone is off and nothing is lost. The action bar offers the way back.
export function StoppedCard({
  control,
  reason,
  copy,
}: {
  control: "pause" | "end";
  reason?: string | null;
  copy: Copy;
}) {
  return (
    <div className="notice notice-info stopped" role="status" data-never-fade="true">
      <span className="notice-icon" aria-hidden="true">
        <Icon name="micOff" size={22} />
      </span>
      <div>
        <strong>{control === "pause" ? copy.job.pausedTitle : copy.job.endedTitle}</strong>
        <p>
          {control === "pause" && reason === "waiting_timeout"
            ? copy.job.managerTimeout
            : control === "pause"
              ? copy.job.pausedBody
              : copy.ended}
        </p>
      </div>
    </div>
  );
}
