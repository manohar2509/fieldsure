import { useSyncExternalStore } from "react";
import { pendingCount } from "../../core/pendingCount";

// The number of approvals waiting, on the "Approvals" tab. Nothing is shown at zero.
export function CountBadge() {
  const count = useSyncExternalStore(pendingCount.subscribe, pendingCount.get);
  if (count === 0) return null;
  return (
    <span className="count-badge" aria-label={String(count)}>
      {count}
    </span>
  );
}
