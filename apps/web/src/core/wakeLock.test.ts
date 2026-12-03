import { describe, expect, it, vi } from "vitest";
import { createWakeLock } from "./wakeLock";

function setup() {
  const listeners: Array<() => void> = [];
  const doc = {
    visibilityState: "visible" as DocumentVisibilityState,
    addEventListener: vi.fn((_t: string, l: () => void) => listeners.push(l)),
    removeEventListener: vi.fn(),
  };
  const sentinels: Array<{ release: ReturnType<typeof vi.fn>; fire: () => void }> = [];
  const nav = {
    wakeLock: {
      request: vi.fn(async () => {
        let onRelease: () => void = () => {};
        const sentinel = {
          release: vi.fn().mockResolvedValue(undefined),
          addEventListener: (_t: "release", l: () => void) => {
            onRelease = l;
          },
          fire: () => onRelease(),
        };
        sentinels.push(sentinel);
        return sentinel;
      }),
    },
  };
  return { doc, nav, sentinels, fireVisibility: () => listeners.forEach((l) => l()) };
}

const flush = () => new Promise((resolve) => setTimeout(resolve, 0));

describe("wake lock", () => {
  it("is taken on acquire and given back on release", async () => {
    const { doc, nav, sentinels } = setup();
    const lock = createWakeLock(nav, doc);
    lock.acquire();
    await flush();
    expect(nav.wakeLock.request).toHaveBeenCalledWith("screen");
    lock.release();
    expect(sentinels[0]!.release).toHaveBeenCalled();
    expect(doc.removeEventListener).toHaveBeenCalled();
  });

  it("is taken again when the page comes back after the browser released it", async () => {
    const { doc, nav, sentinels, fireVisibility } = setup();
    const lock = createWakeLock(nav, doc);
    lock.acquire();
    await flush();
    doc.visibilityState = "hidden";
    sentinels[0]!.fire();
    fireVisibility();
    await flush();
    expect(nav.wakeLock.request).toHaveBeenCalledTimes(1);
    doc.visibilityState = "visible";
    fireVisibility();
    await flush();
    expect(nav.wakeLock.request).toHaveBeenCalledTimes(2);
  });

  it("does not take a second lock while it already holds one", async () => {
    const { doc, nav, fireVisibility } = setup();
    createWakeLock(nav, doc).acquire();
    await flush();
    fireVisibility();
    await flush();
    expect(nav.wakeLock.request).toHaveBeenCalledTimes(1);
  });

  it("does not hold a lock that was released while the request was pending", async () => {
    const { doc, nav, sentinels } = setup();
    const lock = createWakeLock(nav, doc);
    lock.acquire();
    lock.release();
    await flush();
    expect(sentinels[0]!.release).toHaveBeenCalled();
  });

  it("does nothing where the API is missing or refuses", async () => {
    const { doc } = setup();
    expect(() => createWakeLock({}, doc).acquire()).not.toThrow();
    const refusing = { wakeLock: { request: vi.fn().mockRejectedValue(new Error("no")) } };
    const lock = createWakeLock(refusing, doc);
    lock.acquire();
    await flush();
    expect(() => lock.release()).not.toThrow();
  });
});
