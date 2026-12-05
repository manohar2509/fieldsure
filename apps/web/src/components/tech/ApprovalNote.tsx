import type { Copy } from "../../core/copy";
import type { DraftModel } from "../../core/draftModel";
import { approvalNeed } from "../../core/reasons";
import { Icon } from "../ui/Icon";

// Says plainly whether a manager is needed for this draft, from the server's findings. Nothing
// here decides approval: no findings of severity warn means the server found none.
export function ApprovalNote({ draft, copy }: { draft: DraftModel; copy: Copy }) {
  if (draft.lines.length === 0 || draft.blockCodes.length > 0) return null;
  const need = approvalNeed(copy, draft.warnCodes);
  if (!need.needed) {
    return (
      <p className="notice approval-note attn attn-ok" role="status" data-testid="no-approval">
        <Icon name="check" size={18} />
        {copy.noApproval}
      </p>
    );
  }
  return (
    <div className="notice approval-note attn" role="status" data-testid="approval-why">
      <h3>
        <Icon name="alert" size={18} />
        {copy.approvalBecause}
      </h3>
      <ul className="reasons">
        {need.reasons.map((line) => (
          <li key={line}>{line}</li>
        ))}
      </ul>
    </div>
  );
}
