// How many approvals wait for the signed-in manager. The manager screen writes it and the header
// tabs read it, so the badge on "Approvals" is the same number as the list. It is display only.

let count = 0;
const listeners = new Set<() => void>();

export const pendingCount = {
  get: () => count,
  set(next: number) {
    if (next === count) return;
    count = next;
    listeners.forEach((listener) => listener());
  },
  subscribe(listener: () => void) {
    listeners.add(listener);
    return () => listeners.delete(listener);
  },
};
