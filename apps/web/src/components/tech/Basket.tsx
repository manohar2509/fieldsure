import type { DraftModel, LineRow } from "../../core/draftModel";
import type { Copy } from "../../core/copy";
import type { SourceKind } from "../../core/techStage";

const VISIBLE_LINES = 4;

export function sourceText(copy: Copy, kind: SourceKind | undefined): string {
  if (kind === "van") return copy.fromVan;
  if (kind === "depot") return copy.fromDepot;
  if (kind === "procurement") return copy.fromProcurement;
  return "";
}

function moneyText(copy: Copy, line: LineRow, cancel: boolean): string {
  if (cancel) return copy.cancelLine(line.amountShort);
  return line.coverageCode === "covered" ? copy.covered : copy.chargeYou(line.amountShort);
}

// What is on the order, in plain words: quantity, name, who pays, where from. No ids.
export function Basket({
  draft,
  kinds,
  copy,
}: {
  draft: DraftModel;
  kinds: Record<string, SourceKind>;
  copy: Copy;
}) {
  const cancel = draft.kind === "cancel";
  return (
    <div className="basket-wrap">
      <ul className="basket">
        {draft.lines.map((line) => {
          const source = line.warehouseId ? sourceText(copy, kinds[line.warehouseId]) : "";
          return (
            <li key={line.partId} className="basket-line">
              <span className="basket-qty">{line.qtyText}</span>
              <span className="basket-body">
                <strong>{line.name}</strong>
                <span>
                  {moneyText(copy, line, cancel)}
                  {source ? ` · ${source}` : ""}
                </span>
              </span>
            </li>
          );
        })}
      </ul>
      {draft.lines.length > VISIBLE_LINES && (
        <p className="muted basket-more">{copy.moreLines(draft.lines.length - VISIBLE_LINES)}</p>
      )}
      <p className="basket-total">
        {cancel ? copy.cancelLine(draft.totalShort) : copy.customerTotal(draft.totalShort)}
      </p>
    </div>
  );
}
