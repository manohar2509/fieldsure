import type { Copy } from "../../core/copy";
import type { DraftModel } from "../../core/draftModel";
import { orderLevelBlocks, stockChoices } from "../../core/lineStatus";
import type { SourceKind } from "../../core/techStage";
import { Chip } from "../ui/Chip";
import { Icon } from "../ui/Icon";
import { ApprovalNote } from "./ApprovalNote";
import { sourceText } from "./Basket";

function choiceLabel(copy: Copy, kinds: Record<string, SourceKind>, id: string): string {
  const kind = id === "PROCUREMENT" ? "procurement" : kinds[id];
  return kind ? sourceText(copy, kind) : id;
}

// What stops the order or what it needs next, from the server's findings. A blocked order lists
// the sources the server offers for each line; the technician says one (there is no tap-to-pick
// yet, because a change to a draft must go through the agent's tool). With no block, it says
// whether a manager is needed and why.
export function AttentionCard({
  draft,
  kinds,
  copy,
}: {
  draft: DraftModel;
  kinds: Record<string, SourceKind>;
  copy: Copy;
}) {
  if (draft.lines.length === 0) return null;
  if (draft.blockCodes.length === 0) return <ApprovalNote draft={draft} copy={copy} />;
  const stock = stockChoices(draft);
  const others = orderLevelBlocks(draft);
  return (
    <div className="attn attn-stop" role="status" data-testid="blocked-why">
      <h3>
        <Icon name="close" size={18} />
        {copy.job.orderBlockedTitle}
      </h3>
      {stock.map((item) => (
        <div key={item.partId} className="attn-choice">
          <p>{copy.job.pickSource(item.name)}</p>
          <ul className="source-options">
            {item.choices.map((choice) => (
              <li key={choice.warehouseId}>
                <Chip tone="neutral">{choiceLabel(copy, kinds, choice.warehouseId)}</Chip>
              </li>
            ))}
          </ul>
        </div>
      ))}
      {others.map((finding, i) => (
        <p key={`${finding.rule}-${i}`}>
          {finding.code === "CLIENT_CAP_EXCEEDED"
            ? copy.reasonClientCap
            : copy.job.orderBlockedBody}
        </p>
      ))}
      {stock.length > 0 && <p className="attn-hint">{copy.job.saySource}</p>}
    </div>
  );
}
