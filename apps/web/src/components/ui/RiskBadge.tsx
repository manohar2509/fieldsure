import { useId, useState } from "react";
import { copyFor, type Copy } from "../../core/copy";
import { Chip, type Tone } from "./Chip";

export interface RiskReason {
  /** The server's own sentence, for example "This part was replaced recently". */
  text: string;
  /** The rule that made the finding, for example "repeat_repair". Shown small. */
  rule?: string;
}

export type RiskLevel = "clear" | "review" | "stop";

const TONE: Record<RiskLevel, Tone> = { clear: "ok", review: "warn", stop: "stop" };

// The server's findings, never a score. The level is the server's severity; the browser does not
// compute it. It reads "Review, 2 reasons" and opens the list of reasons with the rule behind
// each. With no reasons it is a plain chip and there is nothing to open.
export function RiskBadge({
  level,
  reasons,
  copy = copyFor("en"),
  defaultOpen = false,
}: {
  level: RiskLevel;
  reasons: RiskReason[];
  copy?: Copy;
  defaultOpen?: boolean;
}) {
  const [open, setOpen] = useState(defaultOpen);
  const listId = useId();
  const label =
    level === "clear"
      ? copy.ui.riskClear
      : level === "review"
        ? copy.ui.riskReview(reasons.length)
        : copy.ui.riskStop(reasons.length);
  if (reasons.length === 0) {
    return (
      <span className="risk-badge">
        <Chip tone={TONE[level]}>{label}</Chip>
      </span>
    );
  }
  return (
    <span className="risk-badge">
      <button
        type="button"
        className="risk-toggle"
        aria-expanded={open}
        aria-controls={listId}
        onClick={() => setOpen((value) => !value)}
      >
        <Chip tone={TONE[level]}>{label}</Chip>
      </button>
      {open && (
        <ul id={listId} className="risk-reasons" aria-label={copy.ui.riskWhy}>
          {reasons.map((reason, index) => (
            <li key={`${reason.rule ?? ""}:${index}`}>
              {reason.text}
              {reason.rule && (
                <span className="risk-rule">
                  {" "}
                  {copy.ui.riskRule}: <code>{reason.rule}</code>
                </span>
              )}
            </li>
          ))}
        </ul>
      )}
    </span>
  );
}
