import type { Copy } from "../../core/copy";
import type { Stage } from "../../core/techStage";
import { Icon } from "../ui/Icon";

type StepName = "order" | "manager" | "readback" | "saved";
const ORDER: StepName[] = ["order", "manager", "readback", "saved"];

// Where the job is, in four steps: order, manager, read back, saved. It follows the stage the
// screen already shows. `back` marks the order step in amber when an earlier approval was voided
// or the manager said no, so the technician sees the job stepped back.
export function stepIndex(stage: Stage): number {
  switch (stage) {
    case "ready":
    case "basket":
      return 0;
    case "waiting":
      return 1;
    case "approved":
    case "decide":
      return 2;
    case "saved":
      return 3;
  }
}

// Four joined marks and one line beside them, the same ticks as the example on the first page: a
// tick for a step that is done, a ring for the current one, an empty circle for what is left. The
// line names the current step ("step 2 of 4") and, on the right, the next step, or the time the
// request went to the manager, or the time it was saved. The other names stay for screen readers.
export function StageSteps({
  stage,
  copy,
  back = false,
  sentAt,
  savedAt,
}: {
  stage: Stage;
  copy: Copy;
  back?: boolean;
  sentAt?: string;
  savedAt?: string;
}) {
  const now = stepIndex(stage);
  const names = copy.job.stages;
  const current = ORDER[now]!;
  const next = ORDER[now + 1];
  const time =
    stage === "saved" && savedAt
      ? copy.job.stepSavedAt(savedAt)
      : stage === "waiting" && sentAt
        ? copy.job.stepSent(sentAt)
        : "";
  const right = time || (next ? copy.job.stepNext(names[next]) : "");
  return (
    <div className="stage-progress">
      <ol className="stage-steps" aria-label={names.label}>
        {ORDER.map((name, i) => (
          <li
            key={name}
            aria-current={i === now ? "step" : undefined}
            className={[
              i < now ? "done" : "",
              i === now ? "now" : "",
              i === now && back ? "back" : "",
            ]
              .filter(Boolean)
              .join(" ")}
          >
            <span className="step-node" aria-hidden="true">
              {i < now && <Icon name="check" size={12} />}
            </span>
            <span className="visually-hidden">{names[name]}</span>
          </li>
        ))}
      </ol>
      <p className={`stage-line${back ? " back" : ""}`}>
        <span className="stage-now">
          {copy.job.stepLine(now + 1, ORDER.length, names[current])}
          {back && ` · ${copy.job.stepBack}`}
        </span>
        {right && <span className={`stage-next${time ? " is-time" : ""}`}>{right}</span>}
      </p>
    </div>
  );
}
