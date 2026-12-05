import { useCallback, useEffect, useRef, useState, type ReactNode } from "react";

// The exit animation takes this long (`--dur-exit`). Where motion is reduced, or the browser
// cannot say (tests), the sheet closes at once.
const EXIT_MS = 200;

function motionAllowed(): boolean {
  return (
    typeof window.matchMedia === "function" &&
    !window.matchMedia("(prefers-reduced-motion: reduce)").matches
  );
}

// A bottom sheet over the job screen. Escape and the close button close it.
export function Sheet({
  title,
  closeLabel,
  onClose,
  children,
  className,
}: {
  title: string;
  closeLabel: string;
  onClose(): void;
  children: ReactNode;
  /** Extra class on the backdrop, for a dialog that is centred on a wide screen. */
  className?: string;
}) {
  const closeRef = useRef<HTMLButtonElement>(null);
  const dialogRef = useRef<HTMLDivElement>(null);
  const latestClose = useRef(onClose);
  const [closing, setClosing] = useState(false);
  const closingRef = useRef(false);
  useEffect(() => {
    latestClose.current = onClose;
  }, [onClose]);
  // Escape and the close button both come here: play the exit, then tell the owner.
  const requestClose = useCallback(() => {
    if (closingRef.current) return;
    if (!motionAllowed()) {
      latestClose.current();
      return;
    }
    closingRef.current = true;
    setClosing(true);
    setTimeout(() => latestClose.current(), EXIT_MS);
  }, []);
  useEffect(() => {
    const previous = document.activeElement instanceof HTMLElement ? document.activeElement : null;
    closeRef.current?.focus();
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        event.preventDefault();
        requestClose();
      }
      if (event.key !== "Tab") return;
      const items = Array.from(
        dialogRef.current?.querySelectorAll<HTMLElement>(
          'button:not(:disabled), a[href], input:not(:disabled), select:not(:disabled), textarea:not(:disabled), [tabindex]:not([tabindex="-1"])',
        ) ?? [],
      ).filter(
        (element) =>
          element.tabIndex >= 0 &&
          !element.hidden &&
          !element.closest('[hidden], [aria-hidden="true"]'),
      );
      const first = items[0];
      const last = items.at(-1);
      if (!first || !last) return;
      const active = document.activeElement;
      if (event.shiftKey && (active === first || !dialogRef.current?.contains(active))) {
        event.preventDefault();
        last.focus();
      } else if (!event.shiftKey && (active === last || !dialogRef.current?.contains(active))) {
        event.preventDefault();
        first.focus();
      }
    };
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("keydown", onKey);
      if (previous?.isConnected) previous.focus();
    };
  }, [requestClose]);
  return (
    <div
      className={`sheet-backdrop${closing ? " closing" : ""}${className ? ` ${className}` : ""}`}
    >
      <div ref={dialogRef} role="dialog" aria-modal="true" aria-label={title} className="sheet">
        <header className="sheet-head">
          <h2>{title}</h2>
          <button ref={closeRef} type="button" className="secondary" onClick={requestClose}>
            {closeLabel}
          </button>
        </header>
        <div className="sheet-body">{children}</div>
      </div>
    </div>
  );
}
