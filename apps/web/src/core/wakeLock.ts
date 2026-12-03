// Keeps the screen on while a voice session is open, so a phone on a bench does not go dark.
// Where the Screen Wake Lock API is missing or refuses, it does nothing. The browser releases the
// lock when the page is hidden, so it is taken again when the page is visible and still wanted.

interface Sentinel {
  release(): Promise<void>;
  addEventListener(type: "release", listener: () => void): void;
}

interface WakeNavigator {
  wakeLock?: { request(type: "screen"): Promise<Sentinel> };
}

export interface WakeLockControl {
  acquire(): void;
  release(): void;
}

export function createWakeLock(
  nav: WakeNavigator = typeof navigator === "undefined" ? {} : (navigator as WakeNavigator),
  doc: Pick<Document, "addEventListener" | "removeEventListener" | "visibilityState"> = document,
): WakeLockControl {
  let wanted = false;
  let sentinel: Sentinel | null = null;
  let pending = false;

  async function take() {
    if (!wanted || sentinel || pending || !nav.wakeLock) return;
    if (doc.visibilityState === "hidden") return;
    pending = true;
    try {
      const lock = await nav.wakeLock.request("screen");
      if (!wanted) {
        void lock.release().catch(() => undefined);
        return;
      }
      sentinel = lock;
      lock.addEventListener("release", () => {
        if (sentinel === lock) sentinel = null;
      });
    } catch {
      // Refused (low battery, no permission): the screen simply may dim.
    } finally {
      pending = false;
    }
  }

  const onVisible = () => {
    if (doc.visibilityState === "visible") void take();
  };

  return {
    acquire() {
      if (wanted) return;
      wanted = true;
      doc.addEventListener("visibilitychange", onVisible);
      void take();
    },
    release() {
      wanted = false;
      doc.removeEventListener("visibilitychange", onVisible);
      const lock = sentinel;
      sentinel = null;
      void lock?.release().catch(() => undefined);
    },
  };
}
