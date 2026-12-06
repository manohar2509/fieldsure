import { describe, expect, it } from "vitest";
import {
  ALL_COPY,
  ALL_NATIVE_COPY,
  asLang,
  copyFor,
  hasScriptChoice,
  langAttr,
  LANGUAGES,
} from "./copy";
import { hiNative, teNative } from "./copyNative";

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

// The keys the technician screens read. The manager and dashboard words, the sign-in page hero
// and the example card are not written in native script yet.
const NOT_NATIVE_YET = new Set([
  "appName",
  "dash",
  "mgrx",
  "languageName",
  "elapsed",
  "erpDelivery",
]);
const isManagerKey = (key: string) => key.startsWith("mgr");

function leaves(value: unknown, path: string[] = []): { path: string; text: string }[] {
  if (typeof value === "string") return [{ path: path.join("."), text: value }];
  if (typeof value === "function") {
    const args = Array.from({ length: value.length }, () => 0);
    return [
      { path: path.join("."), text: String((value as (...a: unknown[]) => unknown)(...args)) },
    ];
  }
  if (Array.isArray(value)) return value.flatMap((v, i) => leaves(v, [...path, String(i)]));
  if (value && typeof value === "object")
    return Object.entries(value).flatMap(([k, v]) => leaves(v, [...path, k]));
  return [];
}

// Words that stay in Latin letters on a native screen: the product name, the sign-in provider,
// the web address scheme, the tax names GST and GSTIN (printed on every invoice in Latin letters),
// and the Roman confirm phrase shown as a hint.
const ALLOWED_LATIN =
  /FieldSure|Google|https|GSTIN|GST|HAAN CONFIRM|AVUNU CONFIRM|hi-Latn|te-Latn/g;

describe("native script catalogue", () => {
  it("has the same keys, array lengths and function arities as English", () => {
    const base = shape(ALL_COPY.en);
    for (const lang of LANGUAGES) expect(shape(ALL_NATIVE_COPY[lang])).toEqual(base);
  });

  it("covers every key a technician reads", () => {
    for (const [name, patch] of [
      ["hi", hiNative],
      ["te", teNative],
    ] as const) {
      const have = new Set(Object.keys(patch));
      const missing = Object.keys(ALL_COPY.en).filter(
        (key) => !have.has(key) && !NOT_NATIVE_YET.has(key) && !isManagerKey(key) && key !== "ui",
      );
      expect(missing, `${name} is missing keys`).toEqual([]);
      for (const key of ["liveListening", "liveReadback", "retry"])
        expect(Object.keys(patch.ui ?? {}), name).toContain(key);
    }
  });

  it("is written in the script, with no Latin letters except names that stay as they are", () => {
    for (const [name, patch] of [
      ["hi", hiNative],
      ["te", teNative],
    ] as const) {
      for (const { path, text } of leaves(patch)) {
        const rest = text.replace(ALLOWED_LATIN, "");
        expect(rest, `${name}.${path}: ${text}`).not.toMatch(/[A-Za-z]/);
      }
    }
  });

  it("uses the same numbers and the same placeholders as the Roman words", () => {
    for (const [lang, patch] of [
      ["hi-en", hiNative],
      ["te-en", teNative],
    ] as const) {
      const roman = leaves(ALL_COPY[lang]);
      const native = leaves(patch);
      for (const { path, text } of native) {
        const twin = roman.find((entry) => entry.path === path);
        if (!twin) continue;
        const digits = (value: string) => value.replace(/\D/g, "");
        expect(digits(text), `${lang}.${path}`).toBe(digits(twin.text));
      }
    }
  });

  it("keeps the confirm phrase the server accepts, in script, with the Roman form as a hint", () => {
    expect(copyFor("hi-en", "native").phrase).toBe("हाँ कन्फर्म");
    expect(copyFor("te-en", "native").phrase).toBe("అవును కన్ఫర్మ్");
    expect(copyFor("hi-en", "native").phraseScript).toBe("HAAN CONFIRM");
    expect(copyFor("hi-en", "roman").phrase).toBe("HAAN CONFIRM");
  });

  it("falls back to the Roman words for what has no native wording yet", () => {
    expect(copyFor("hi-en", "native").mgrDone("Ravi")).toBe(
      copyFor("hi-en", "roman").mgrDone("Ravi"),
    );
    expect(copyFor("hi-en", "native").dash.approved).toBe(copyFor("hi-en", "roman").dash.approved);
    expect(copyFor("hi-en", "native").greeting("Ravi")).toBe("नमस्ते Ravi");
  });

  it("leaves English as it is, and says which languages have a script choice", () => {
    expect(copyFor("en", "native")).toBe(copyFor("en", "roman"));
    expect(hasScriptChoice("en")).toBe(false);
    expect(hasScriptChoice("hi-en")).toBe(true);
    expect(hasScriptChoice("te-en")).toBe(true);
  });

  it("marks native script as hi or te, and the Roman words as Latin", () => {
    expect(langAttr("hi-en", "native")).toBe("hi");
    expect(langAttr("te-en", "native")).toBe("te");
    expect(langAttr("hi-en", "roman")).toBe("hi-Latn");
    expect(langAttr("te-en", "roman")).toBe("te-Latn");
    expect(langAttr("en", "native")).toBe("en");
  });
});
