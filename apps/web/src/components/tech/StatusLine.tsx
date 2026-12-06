import type { Copy } from "../../core/copy";
import type { DraftModel } from "../../core/draftModel";

// "Where am I": the phase and the version in one plain line. The agent says the same sentence when
// the technician comes back to the job (services/core/domain/flow_status.py).
export function StatusLine({ draft, copy }: { draft: DraftModel | null; copy: Copy }) {
  if (!draft || !draft.phase || draft.phase === "IDLE") return null;
  const say = copy.whereAmI[draft.phase];
  if (!say) return null;
  return (
    <p className="visually-hidden status-line" role="status" data-testid="where-am-i">
      {draft.phase === "DRAFTING" && draft.lastDecision === "rejected"
        ? `${copy.managerNo}.`
        : say(draft.version)}
    </p>
  );
}
