import { describe, expect, it, vi } from "vitest";
import { createLevelStore, frameLevel, LEVEL_STEPS } from "./micLevel";

const tone = (amplitude: number) =>
  Int16Array.from({ length: 320 }, (_, i) => (i % 2 ? amplitude : -amplitude));

describe("microphone level", () => {
  it("reads silence as zero and speech as most of the bar", () => {
    expect(frameLevel(new Int16Array(320))).toBe(0);
    expect(frameLevel(new Int16Array(0))).toBe(0);
    expect(frameLevel(tone(300))).toBeLessThan(0.45);
    expect(frameLevel(tone(8000))).toBeGreaterThan(0.7);
    expect(frameLevel(tone(32767))).toBe(1);
  });

  it("rises at once, falls slowly, and only tells listeners when the bar changes", () => {
    const store = createLevelStore();
    const listener = vi.fn();
    store.subscribe(listener);
    store.push(1);
    expect(store.get()).toBe(LEVEL_STEPS);
    expect(listener).toHaveBeenCalledTimes(1);
    store.push(1);
    expect(listener).toHaveBeenCalledTimes(1);
    store.push(0);
    expect(store.get()).toBeLessThan(LEVEL_STEPS);
    expect(store.get()).toBeGreaterThan(0);
    store.reset();
    expect(store.get()).toBe(0);
  });

  it("stops telling a listener that unsubscribed", () => {
    const store = createLevelStore();
    const listener = vi.fn();
    store.subscribe(listener)();
    store.push(1);
    expect(listener).not.toHaveBeenCalled();
  });
});
