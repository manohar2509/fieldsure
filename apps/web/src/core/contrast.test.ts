import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { describe, expect, it } from "vitest";

const css = readFileSync(resolve(import.meta.dirname, "../styles/tokens.css"), "utf8");

// Colour tokens of one block, e.g. `:root {` or `:root.bright-sun {`.
function tokens(selector: string): Record<string, string> {
  const start = css.indexOf(`${selector} {`);
  const body = css.slice(start, css.indexOf("}", start));
  return Object.fromEntries(
    [...body.matchAll(/--([a-z0-9-]+): (#[0-9a-f]{3,6});/g)].map((m) => [m[1]!, m[2]!]),
  );
}

function channel(hex: string): number[] {
  const full = hex.length === 4 ? `#${[...hex.slice(1)].map((c) => c + c).join("")}` : hex;
  return [1, 3, 5].map((i) => Number.parseInt(full.slice(i, i + 2), 16) / 255);
}

function luminance(hex: string): number {
  const [r, g, b] = channel(hex).map((c) =>
    c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4,
  );
  return 0.2126 * r! + 0.7152 * g! + 0.0722 * b!;
}

export function contrast(a: string, b: string): number {
  const [hi, lo] = [luminance(a), luminance(b)].sort((x, y) => y - x);
  return (hi! + 0.05) / (lo! + 0.05);
}

describe("colour contrast of the theme tokens", () => {
  const base = tokens(":root");
  const sun = { ...base, ...tokens(":root.bright-sun") };
  const night = { ...base, ...tokens(".ink-night") };

  const pairs: [string, string][] = [
    ["text", "bg"],
    ["text", "card"],
    ["text", "surface-2"],
    ["on-accent", "accent"],
    ["on-ink", "ink"],
    ["on-ink-muted", "ink"],
    ["on-ink-warn", "ink"],
    ["on-ink-speak", "ink"],
    ["on-ink-go", "ink"],
    ["on-ink-stop", "ink"],
    ["on-ink-accent", "ink"],
    ["on-ink", "ink-2"],
    ["on-go", "go"],
    ["on-stop", "stop"],
    ["error", "card"],
    ["warn-text", "warn-bg"],
    ["ok-text", "ok-bg"],
    ["stop-text", "stop-bg"],
    ["info-text", "info-bg"],
    ["accent", "card"],
    ["accent", "bg"],
    ["accent", "accent-tint"],
    ["speak", "speak-bg"],
    ["muted", "card"],
    ["muted", "bg"],
    ["warn-text", "card"],
    ["info-text", "card"],
    ["ok-text", "card"],
    ["stop-text", "card"],
  ];

  it("keeps all text and button colours at 4.5:1 or better, and primary text at 7:1", () => {
    for (const [fg, bg] of pairs) {
      expect(contrast(base[fg]!, base[bg]!), `${fg} on ${bg}`).toBeGreaterThanOrEqual(4.5);
    }
    expect(contrast(base["text"]!, base["bg"]!)).toBeGreaterThanOrEqual(7);
    expect(contrast(base["text"]!, base["card"]!)).toBeGreaterThanOrEqual(7);
  });

  it("keeps everything at 7:1 or better in the bright sun theme", () => {
    for (const [fg, bg] of pairs) {
      expect(contrast(sun[fg]!, sun[bg]!), `${fg} on ${bg}`).toBeGreaterThanOrEqual(7);
    }
  });

  it("keeps the marks on the ink header (progress bar, tab underline) at 3:1", () => {
    expect(contrast(base["ink-accent"]!, base["ink"]!)).toBeGreaterThanOrEqual(3);
  });

  it("keeps borders and focus rings at 3:1 against the page and the card", () => {
    for (const theme of [base, sun, night]) {
      expect(contrast(theme["line"]!, theme["bg"]!)).toBeGreaterThanOrEqual(3);
      expect(contrast(theme["line"]!, theme["card"]!)).toBeGreaterThanOrEqual(3);
      expect(contrast(theme["focus"]!, theme["bg"]!)).toBeGreaterThanOrEqual(3);
    }
  });

  it("keeps the Ink Night pairs at 4.5:1 or better", () => {
    for (const [fg, bg] of pairs) {
      expect(contrast(night[fg]!, night[bg]!), `${fg} on ${bg}`).toBeGreaterThanOrEqual(4.5);
    }
    expect(contrast(night["text"]!, night["bg"]!)).toBeGreaterThanOrEqual(7);
    expect(contrast(night["on-go"]!, night["go"]!)).toBeGreaterThanOrEqual(4.5);
    expect(contrast(night["on-stop"]!, night["stop"]!)).toBeGreaterThanOrEqual(4.5);
  });

  it("matches the pairs in docs/ux/design-language.md section 7 for Paper and Indigo", () => {
    expect(contrast(base["text"]!, base["bg"]!)).toBeCloseTo(16.7, 0);
    expect(contrast(base["accent"]!, base["bg"]!)).toBeCloseTo(7.54, 1);
    expect(contrast(base["speak"]!, base["speak-bg"]!)).toBeCloseTo(5.4, 1);
  });

  it("measures contrast the standard way", () => {
    expect(contrast("#000000", "#ffffff")).toBeCloseTo(21, 0);
    expect(contrast("#777777", "#ffffff")).toBeLessThan(7);
  });
});
