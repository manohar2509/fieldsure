import type { Copy } from "../../core/copy";
import type { Stage } from "../../core/techStage";

type StepName = "order" | "manager" | "readback" | "saved";
const ORDER: StepName[] = ["order", "manager", "readback", "saved"];

// Where the job is, in four words: order, manager, read back, saved. It follows the stage the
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

export function StageSteps({
  stage,
  copy,
  back = false,
}: {
  stage: Stage;
  copy: Copy;
  back?: boolean;
}) {
  const now = stepIndex(stage);
  return (
    <ol className="stage-steps" aria-label={copy.job.stages.label}>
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
          {copy.job.stages[name]}
        </li>
      ))}
    </ol>
  );
}
