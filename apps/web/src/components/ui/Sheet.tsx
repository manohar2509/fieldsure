import { useEffect, useRef, type ReactNode } from "react";

// A bottom sheet over the job screen. Escape and the close button close it.
export function Sheet({
  title,
  closeLabel,
  onClose,
  children,
}: {
  title: string;
  closeLabel: string;
  onClose(): void;
  children: ReactNode;
}) {
  const closeRef = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    closeRef.current?.focus();
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") onClose();
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [onClose]);
  return (
    <div className="sheet-backdrop">
      <div role="dialog" aria-modal="true" aria-label={title} className="sheet">
        <header className="sheet-head">
          <h2>{title}</h2>
          <button ref={closeRef} type="button" className="secondary" onClick={onClose}>
            {closeLabel}
          </button>
        </header>
        <div className="sheet-body">{children}</div>
      </div>
    </div>
  );
}
