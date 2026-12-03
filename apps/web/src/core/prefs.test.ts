import { afterEach, describe, expect, it, vi } from "vitest";
import {
  DEFAULT_PREFS,
  firstRunDone,
  getPrefs,
  markFirstRunDone,
  resetPrefsCache,
  setPrefs,
} from "./prefs";

afterEach(() => {
  localStorage.clear();
  resetPrefsCache();
});

describe("prefs", () => {
  it("starts with the defaults and remembers a change across a reload", () => {
    expect(getPrefs()).toEqual(DEFAULT_PREFS);
    setPrefs({ noisyPlace: true, sound: false });
    resetPrefsCache();
    expect(getPrefs()).toMatchObject({ noisyPlace: true, sound: false, vibration: true });
  });

  it("falls back to the defaults for damaged or blocked storage", () => {
    localStorage.setItem("fieldsure.prefs", "{not json");
    resetPrefsCache();
    expect(getPrefs()).toEqual(DEFAULT_PREFS);
    vi.spyOn(Storage.prototype, "getItem").mockImplementation(() => {
      throw new Error("blocked");
    });
    resetPrefsCache();
    expect(getPrefs()).toEqual(DEFAULT_PREFS);
  });

  it("still applies a change when storage refuses the write", () => {
    vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => {
      throw new Error("full");
    });
    setPrefs({ brightSun: true });
    expect(getPrefs().brightSun).toBe(true);
  });

  it("remembers the first-run walk-through per person", () => {
    expect(firstRunDone("T-17")).toBe(false);
    markFirstRunDone("T-17");
    expect(firstRunDone("T-17")).toBe(true);
    expect(firstRunDone("T-22")).toBe(false);
  });
});
