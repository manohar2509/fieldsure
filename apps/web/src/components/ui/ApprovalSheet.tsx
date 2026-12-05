import { useEffect, useRef, useState, type ReactNode } from "react";
import { Sheet } from "./Sheet";

// The manager's approval sheet, as a shell: layout, focus and the stale-swap rule, with no data
// fetching and no decision logic. The caller passes the already prepared content. Order of
// content: who, job and age, why you, what, total, limit meter, note, then the sticky footer.
// Built on `Sheet`, so Escape closes it, focus is trapped and returns to the opener, and focus
// opens on the close control, never on Approve.
export function ApprovalSheet({
  title,
  closeLabel,
  meta,
  why,
  children,
  total,
  limit,
  note,
  approveLabel,
  rejectLabel,
  safetyLine,
  versionKey,
  stale,
  disabled = false,
  error,
  onApprove,
  onReject,
  onClose,
}: {
  title: string;
  closeLabel: string;
  /** Who asked, which job, how old. */
  meta?: ReactNode;
  /** The "Why you" findings, for example a list with RiskBadge. */
  why?: ReactNode;
  /** The "What" lines. They are present at the first frame, never animated in. */
  children: ReactNode;
  total?: ReactNode;
  limit?: ReactNode;
  note?: ReactNode;
  approveLabel: string;
  rejectLabel: string;
  /** "You approve exactly this order, v1 8f40cbf7. If it changes, the approval ends." */
  safetyLine: string;
  /**
   * Identity of what is on screen, for example `${draftId}:${version}`. When it changes while the
   * sheet is open, Approve is off for one second so a tap meant for the old order cannot land.
   */
  versionKey?: string;
  /** The banner shown when the order changed under the manager. It stays until `onSeeNew`. */
  stale?: { text: string; seeNewLabel: string; onSeeNew(): void } | null;
  /** Turns both decision buttons off: saving, no connection, or a request that is no longer open. */
  disabled?: boolean;
  /** A problem with the last decision, shown above the buttons where it cannot scroll away. */
  error?: string | null;
  onApprove(): void;
  onReject(): void;
  onClose(): void;
}) {
  const [guarded, setGuarded] = useState(false);
  const first = useRef(versionKey);
  useEffect(() => {
    if (first.current === versionKey) return;
    first.current = versionKey;
    setGuarded(true);
    const timer = setTimeout(() => setGuarded(false), 1000);
    return () => clearTimeout(timer);
  }, [versionKey]);
  return (
    <Sheet title={title} closeLabel={closeLabel} onClose={onClose}>
      <div className="approval-sheet" data-static="true">
        {stale && (
          <div className="banner banner-stop" role="alert" data-never-fade="true">
            <p>{stale.text}</p>
            <button type="button" onClick={stale.onSeeNew}>
              {stale.seeNewLabel}
            </button>
          </div>
        )}
        {meta && <div className="approval-meta">{meta}</div>}
        {why && <section className="approval-block approval-why">{why}</section>}
        <section className="approval-block approval-what" data-static="true">
          {children}
        </section>
        {total && (
          <div className="approval-total" data-static="true">
            {total}
          </div>
        )}
        {limit && <div data-static="true">{limit}</div>}
        {note && <div className="approval-note">{note}</div>}
        <footer className="approval-footer" data-static="true">
          {error && (
            <p role="alert" className="error">
              {error}
            </p>
          )}
          <button type="button" className="reject" disabled={disabled} onClick={onReject}>
            {rejectLabel}
          </button>
          <button
            type="button"
            className="go primary"
            disabled={guarded || disabled}
            onClick={onApprove}
          >
            {approveLabel}
          </button>
          <p className="muted">{safetyLine}</p>
        </footer>
      </div>
    </Sheet>
  );
}
