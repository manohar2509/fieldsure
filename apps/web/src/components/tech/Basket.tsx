import { useEffect, useRef, useState } from "react";
import { diffLines, type DraftModel, type LineDiff, type LineRow } from "../../core/draftModel";
import type { Copy } from "../../core/copy";
import type { SourceKind } from "../../core/techStage";
import { lineStatuses, type LineStatus } from "../../core/lineStatus";
import { Chip } from "../ui/Chip";
import { Icon, type IconName } from "../ui/Icon";

const VISIBLE_LINES = 4;
const NO_CHANGE: LineDiff = { marks: new Map(), before: new Map(), removed: [] };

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

export interface Changes {
  diff: LineDiff;
  message: string;
  version: number;
  previousTotal: string | null;
}

const NOTHING: Changes = { diff: NO_CHANGE, message: "", version: 0, previousTotal: null };

// What changed since the version before, for the same draft. The marks stay until the next
// change, so with reduced motion they are a static mark and not a flash.
export function useLineChanges(draft: DraftModel | null, copy: Copy): Changes {
  const last = useRef<{
    id: string;
    version: number;
    lines: LineRow[];
    total: string;
  } | null>(null);
  const [state, setState] = useState<Changes>(NOTHING);
  useEffect(() => {
    if (!draft) return;
    const before = last.current;
    last.current = {
      id: draft.draftId,
      version: draft.version,
      lines: draft.lines,
      total: draft.totalShort,
    };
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
    setState({
      diff,
      message: said.join(". "),
      version: draft.version,
      previousTotal: before.total !== draft.totalShort ? before.total : null,
    });
  }, [draft, copy]);
  return state;
}

const MARK_ICON: Record<"ok" | "warn" | "stop" | "added" | "changed" | "removed", IconName> = {
  ok: "check",
  warn: "alert",
  stop: "close",
  added: "plus",
  changed: "swap",
  removed: "close",
};

// The mark in front of a line. A problem outranks a change: a line that is blocked says so even
// when it is also new.
function markOf(status: LineStatus, change: "added" | "changed" | undefined) {
  if (status.tone !== "ok") return status.tone;
  return change ?? "ok";
}

// The place a line is drawn from, in words. The procurement pseudo-warehouse is not in the job's
// stock lines, so it is named here.
export function sourceLabel(
  copy: Copy,
  kinds: Record<string, SourceKind>,
  id: string | null,
): string {
  if (!id) return "";
  return sourceText(copy, id === "PROCUREMENT" ? "procurement" : kinds[id]);
}

// Where a whole part comes from. A part split by the server says how many come from each place:
// "2 from van · 1 from depot · 1 to be ordered".
export function lineSource(copy: Copy, kinds: Record<string, SourceKind>, line: LineRow): string {
  if (line.portions.length < 2) return sourceLabel(copy, kinds, line.warehouseId);
  return line.portions
    .map((p) => [p.qtyText, sourceLabel(copy, kinds, p.warehouseId)].filter(Boolean).join(" "))
    .join(" · ");
}

// What is on the order, in plain words: a mark, the name, who pays, where from, the quantity. No
// ids. A line that changed in the newest version says so with a mark, a word and a line style, and
// keeps the old value struck through; a removed line stays, struck through, until the next change.
export function Basket({
  draft,
  kinds,
  copy,
  announce = true,
  changes,
}: {
  draft: DraftModel;
  kinds: Record<string, SourceKind>;
  copy: Copy;
  /** Changes tracked by the screen, so they survive a swap between read-back and the order. */
  changes?: Changes;
  /** False on screens that must have no live region (the waiting screen's seconds). */
  announce?: boolean;
}) {
  const cancel = draft.kind === "cancel";
  const own = useLineChanges(draft, copy);
  const { diff, message, version, previousTotal } = changes ?? own;
  const statuses = lineStatuses(draft);
  const changed = diff.marks.size > 0 || diff.removed.length > 0;
  return (
    <div className="order-wrap">
      {changed && (
        <div className="change-strip" data-testid="change-strip">
          <h3>{copy.job.changeStrip(version)}</h3>
          <ul>
            {draft.lines.flatMap((line) => {
              const mark = diff.marks.get(line.partId);
              if (!mark) return [];
              const old = diff.before.get(line.partId);
              return [
                <li key={line.partId}>
                  <b aria-hidden="true">{mark === "added" ? "+" : "↔"}</b>
                  <span>
                    {mark === "added" ? copy.job.addedTag : copy.job.changedTag}:{" "}
                    <strong className="u">{line.name}</strong>{" "}
                    {old && old.qty !== line.qty && (
                      <>
                        <s>{old.qtyText}</s> → <span className="u">{line.qtyText}</span>
                      </>
                    )}
                    {!old && line.qtyText}
                  </span>
                </li>,
              ];
            })}
            {diff.removed.map((line) => (
              <li key={`gone-${line.partId}`} className="rm">
                <b aria-hidden="true">✕</b>
                <span>
                  {copy.job.removedTag}: <s>{line.name}</s>
                </span>
              </li>
            ))}
          </ul>
        </div>
      )}
      <ul className="order-card">
        {draft.lines.map((line) => {
          const status = statuses.get(line.partId) ?? { tone: "ok" as const, reason: null };
          const change = diff.marks.get(line.partId);
          const old = diff.before.get(line.partId);
          const source = lineSource(copy, kinds, line);
          const oldSource = old && old.warehouseId !== line.warehouseId ? old.warehouseId : null;
          const detail =
            status.reason === "stock"
              ? copy.job.stockLine
              : [
                  status.reason === "repeat" ? copy.job.repeatLine : null,
                  cancel && draft.lines.length === 1 ? null : moneyText(copy, line, cancel),
                  source || null,
                ]
                  .filter(Boolean)
                  .join(" · ");
          const mark = markOf(status, change);
          return (
            <li
              key={line.partId}
              className={`order-line tone-${status.tone}${change ? ` line-${change}` : ""}`}
            >
              <span className={`order-mark mark-${mark}`} aria-hidden="true">
                <Icon name={MARK_ICON[mark]} size={16} />
              </span>
              <span className="order-body">
                <span className="order-name">
                  <strong className={change === "added" ? "u" : undefined}>{line.name}</strong>
                  {change && (
                    <Chip tone="info">
                      {change === "added" ? copy.job.addedTag : copy.job.changedTag}
                    </Chip>
                  )}
                </span>
                <small className={status.reason === "stock" ? "bad" : undefined}>
                  {detail}
                  {oldSource && (
                    <>
                      {" · "}
                      <s>{sourceLabel(copy, kinds, oldSource)}</s>
                    </>
                  )}
                </small>
              </span>
              <span className="order-qty">
                {old && old.qty !== line.qty ? (
                  <>
                    <s>{old.qtyText}</s>
                    <span className="ud">{line.qtyText}</span>
                  </>
                ) : (
                  line.qtyText
                )}
              </span>
            </li>
          );
        })}
        {diff.removed.map((line) => (
          <li key={`gone-${line.partId}`} className="order-line line-removed">
            <span className="order-mark mark-removed" aria-hidden="true">
              <Icon name="close" size={16} />
            </span>
            <span className="order-body">
              <span className="order-name">
                <strong>{line.name}</strong>
                <Chip>{copy.job.removedTag}</Chip>
              </span>
            </span>
            <span className="order-qty">{line.qtyText}</span>
          </li>
        ))}
      </ul>
      {draft.lines.length > VISIBLE_LINES && (
        <p className="muted basket-more">{copy.moreLines(draft.lines.length - VISIBLE_LINES)}</p>
      )}
      <p className="order-total">
        {previousTotal && <s>{previousTotal}</s>}
        <span>
          {cancel ? copy.cancelLine(draft.totalShort) : copy.customerTotal(draft.totalShort)}
        </span>
      </p>
      {diff.removed.length > 0 && <p className="muted">{copy.job.removedHint}</p>}
      {announce && (
        <p className="visually-hidden" role="status">
          {message}
        </p>
      )}
    </div>
  );
}
