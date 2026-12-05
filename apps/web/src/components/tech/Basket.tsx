import { useEffect, useRef, useState } from "react";
import { diffLines, type DraftModel, type LineDiff, type LineRow } from "../../core/draftModel";
import type { Copy } from "../../core/copy";
import type { SourceKind } from "../../core/techStage";
import { Chip } from "../ui/Chip";

const VISIBLE_LINES = 4;
const NO_CHANGE: LineDiff = { marks: new Map(), removed: [] };

export function sourceText(copy: Copy, kind: SourceKind | undefined): string {
  if (kind === "van") return copy.fromVan;
  if (kind === "depot") return copy.fromDepot;
  if (kind === "procurement") return copy.fromProcurement;
  return "";
}

export function moneyText(copy: Copy, line: LineRow, cancel: boolean): string {
  if (cancel) return copy.cancelLine(line.amountShort);
  return line.coverageCode === "covered" ? copy.covered : copy.chargeYou(line.amountShort);
}

// What changed since the version before, for the same draft. The marks stay until the next
// change, so with reduced motion they are a static mark and not a flash.
function useLineChanges(draft: DraftModel, copy: Copy): { diff: LineDiff; message: string } {
  const last = useRef<{ id: string; version: number; lines: LineRow[] } | null>(null);
  const [state, setState] = useState({ diff: NO_CHANGE, message: "" });
  useEffect(() => {
    const before = last.current;
    last.current = { id: draft.draftId, version: draft.version, lines: draft.lines };
    if (!before || before.id !== draft.draftId || before.version === draft.version) return;
    const diff = diffLines(before.lines, draft.lines);
    const said = [
      ...draft.lines.flatMap((line) => {
        const mark = diff.marks.get(line.partId);
        if (!mark) return [];
        const what = `${line.name}, ${line.qtyText}`;
        return mark === "added" ? copy.job.lineAdded(what) : copy.job.lineChanged(what);
      }),
      ...diff.removed.map((line) => copy.job.lineRemoved(line.name)),
    ];
    setState({ diff, message: said.join(". ") });
  }, [draft, copy]);
  return state;
}

// What is on the order, in plain words: quantity, name, who pays, where from. No ids. A line that
// changed in the newest version carries a word as well as a highlight.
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
  const { diff, message } = useLineChanges(draft, copy);
  return (
    <div className="basket-wrap">
      <ul className="basket">
        {draft.lines.map((line) => {
          const source = line.warehouseId ? sourceText(copy, kinds[line.warehouseId]) : "";
          const mark = diff.marks.get(line.partId);
          return (
            <li key={line.partId} className={`basket-line${mark ? ` line-${mark}` : ""}`}>
              <span className="basket-qty">{line.qtyText}</span>
              <span className="basket-body">
                <strong>{line.name}</strong>
                <span>
                  {moneyText(copy, line, cancel)}
                  {source ? ` · ${source}` : ""}
                </span>
              </span>
              {mark && (
                <Chip tone="info">
                  {mark === "added" ? copy.job.addedTag : copy.job.changedTag}
                </Chip>
              )}
            </li>
          );
        })}
        {diff.removed.map((line) => (
          <li key={`gone-${line.partId}`} className="basket-line line-removed">
            <span className="basket-qty">{line.qtyText}</span>
            <span className="basket-body">
              <strong>{line.name}</strong>
            </span>
            <Chip>{copy.job.removedTag}</Chip>
          </li>
        ))}
      </ul>
      {draft.lines.length > VISIBLE_LINES && (
        <p className="muted basket-more">{copy.moreLines(draft.lines.length - VISIBLE_LINES)}</p>
      )}
      <p className="basket-total">
        {cancel ? copy.cancelLine(draft.totalShort) : copy.customerTotal(draft.totalShort)}
      </p>
      <p className="visually-hidden" role="status">
        {message}
      </p>
    </div>
  );
}
