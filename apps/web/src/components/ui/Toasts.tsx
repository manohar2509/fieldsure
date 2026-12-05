import { useCallback, useEffect, useRef, useState } from "react";

export interface Toast {
  id: number;
  text: string;
  error: boolean;
}

export const TOAST_LIFETIME_MS = 5000;

// Short messages that fade by themselves. Errors stay until dismissed. Each toast is a live region.
export function useToasts() {
  const [toasts, setToasts] = useState<Toast[]>([]);
  const next = useRef(0);
  const dismiss = useCallback(
    (id: number) => setToasts((all) => all.filter((t) => t.id !== id)),
    [],
  );
  const push = useCallback((text: string, error = false) => {
    const id = next.current++;
    setToasts((all) => [...all.slice(-2), { id, text, error }]);
  }, []);
  return { toasts, push, dismiss };
}

// Information and success only. The timer pauses on hover, on focus and while the tab is hidden,
// and carries on with what was left. Errors stay until dismissed. Never use a toast for a pending
// approval, a read-back, a stale version or anything the user must act on.
function ToastItem({ toast, onDismiss }: { toast: Toast; onDismiss(id: number): void }) {
  const [paused, setPaused] = useState(false);
  const [hidden, setHidden] = useState(
    typeof document !== "undefined" && document.visibilityState === "hidden",
  );
  const left = useRef(TOAST_LIFETIME_MS);
  useEffect(() => {
    const onVisibility = () => setHidden(document.visibilityState === "hidden");
    document.addEventListener("visibilitychange", onVisibility);
    return () => document.removeEventListener("visibilitychange", onVisibility);
  }, []);
  const holding = paused || hidden;
  useEffect(() => {
    if (toast.error || holding) return;
    const started = Date.now();
    const timer = setTimeout(() => onDismiss(toast.id), left.current);
    return () => {
      clearTimeout(timer);
      left.current = Math.max(0, left.current - (Date.now() - started));
    };
  }, [toast, holding, onDismiss]);
  return (
    <div
      className={toast.error ? "toast toast-error" : "toast"}
      role={toast.error ? "alert" : "status"}
      onMouseEnter={() => setPaused(true)}
      onMouseLeave={() => setPaused(false)}
      onFocus={() => setPaused(true)}
      onBlur={() => setPaused(false)}
    >
      <span>{toast.text}</span>
      <button type="button" aria-label="Dismiss" onClick={() => onDismiss(toast.id)}>
        OK
      </button>
    </div>
  );
}

export function ToastRegion({
  toasts,
  onDismiss,
}: {
  toasts: Toast[];
  onDismiss(id: number): void;
}) {
  if (toasts.length === 0) return null;
  return (
    <div className="toasts">
      {toasts.map((toast) => (
        <ToastItem key={toast.id} toast={toast} onDismiss={onDismiss} />
      ))}
    </div>
  );
}
