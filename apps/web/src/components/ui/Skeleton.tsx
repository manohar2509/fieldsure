import { useEffect, useState } from "react";

// Placeholder lines while a list loads. Hidden from screen readers; the page announces results.
// Nothing shows for the first `delayMs` so a quick load does not flicker. With `onRetry` it turns
// into a plain error with a retry after `failAfterMs`. The shimmer is flat when motion is reduced.
export function Skeleton({
  lines = 3,
  delayMs = 200,
  failAfterMs = 8000,
  onRetry,
  failedText = "This is taking too long.",
  retryLabel = "Try again",
}: {
  lines?: number;
  delayMs?: number;
  failAfterMs?: number;
  onRetry?(): void;
  failedText?: string;
  retryLabel?: string;
}) {
  const [phase, setPhase] = useState<"hidden" | "shown" | "failed">(
    delayMs > 0 ? "hidden" : "shown",
  );
  useEffect(() => {
    const show = delayMs > 0 ? setTimeout(() => setPhase("shown"), delayMs) : undefined;
    const fail = onRetry ? setTimeout(() => setPhase("failed"), failAfterMs) : undefined;
    return () => {
      clearTimeout(show);
      clearTimeout(fail);
    };
  }, [delayMs, failAfterMs, onRetry]);
  if (phase === "failed" && onRetry) {
    return (
      <div className="skeleton-failed" role="alert">
        <p>{failedText}</p>
        <button type="button" onClick={onRetry}>
          {retryLabel}
        </button>
      </div>
    );
  }
  if (phase === "hidden") return null;
  return (
    <div className="stack skeleton-group" aria-hidden="true">
      {Array.from({ length: lines }, (_, index) => (
        <span key={index} className="skeleton" style={{ width: `${100 - index * 12}%` }} />
      ))}
    </div>
  );
}
