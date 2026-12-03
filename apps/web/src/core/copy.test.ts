import { describe, expect, it } from "vitest";
import { ALL_COPY, asLang, copyFor, LANGUAGES } from "./copy";

function shape(value: unknown): unknown {
  if (typeof value === "function") return `fn:${value.length}`;
  if (Array.isArray(value)) return value.map(shape);
  if (value && typeof value === "object")
    return Object.fromEntries(Object.entries(value).map(([k, v]) => [k, shape(v)]));
  return typeof value;
}

describe("copy catalogue", () => {
  it("has the same keys, array lengths and function arities in every language", () => {
    const base = shape(ALL_COPY.en);
    for (const lang of LANGUAGES) expect(shape(ALL_COPY[lang])).toEqual(base);
  });

  it("falls back to English for an unknown language", () => {
    expect(asLang("hi-en")).toBe("hi-en");
    expect(asLang("te-en")).toBe("te-en");
    expect(asLang("fr")).toBe("en");
    expect(asLang(undefined)).toBe("en");
  });

  it("speaks each language's own words", () => {
    expect(copyFor("en").start).toBe("START");
    expect(copyFor("hi-en").start).toBe("SHURU");
    expect(copyFor("te-en").start).toBe("START CHEYYI");
    expect(copyFor("hi-en").greeting("Ravi")).toBe("Namaste Ravi");
  });

  it("shows the confirm phrase that Core accepts for each language", () => {
    expect(copyFor("en").phrase).toBe("YES CONFIRM");
    expect(copyFor("hi-en").phrase).toBe("HAAN CONFIRM");
    expect(copyFor("te-en").phrase).toBe("AVUNU CONFIRM");
  });

  it("never leaves a string empty except the English-only script line", () => {
    for (const lang of LANGUAGES) {
      const copy = ALL_COPY[lang] as unknown as Record<string, unknown>;
      for (const [key, value] of Object.entries(copy)) {
        if (typeof value === "string" && key !== "phraseScript") expect(value, key).not.toBe("");
      }
    }
  });
});
