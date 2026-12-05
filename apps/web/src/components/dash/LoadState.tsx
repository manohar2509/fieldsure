import { Skeleton } from "../ui/Skeleton";

// What a list shows before its first answer: lines while it loads, then a plain error with a
// retry if the load failed or takes too long. Once the list has loaded this is not shown.
export function LoadState({
  state,
  onRetry,
  what,
}: {
  state: "loading" | "ready" | "failed";
  onRetry(): void;
  what: string;
}) {
  if (state === "ready") return null;
  if (state === "failed")
    return (
      <div className="skeleton-failed" role="alert">
        <p>{what} could not be loaded.</p>
        <button type="button" onClick={onRetry}>
          Try again
        </button>
      </div>
    );
  return <Skeleton lines={4} onRetry={onRetry} failedText={`${what} is taking too long.`} />;
}
