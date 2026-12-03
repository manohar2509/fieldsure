import type { ReactNode } from "react";

// The pinned bottom bar: the one place the technician has to touch. It stays inside the thumb zone
// and clear of the phone's home indicator.
export function ActionBar({ children }: { children: ReactNode }) {
  return <div className="action-bar">{children}</div>;
}
