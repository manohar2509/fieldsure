import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { describe, expect, it } from "vitest";

const css = readFileSync(resolve(import.meta.dirname, "../styles.css"), "utf8");

// Colour tokens of one block, e.g. `:root {` or `:root.bright-sun {`.
function tokens(selector: string): Record<string, string> {
  const start = css.indexOf(`${selector} {`);
  const body = css.slice(start, css.indexOf("}", start));
  return Object.fromEntries(
    [...body.matchAll(/--([a-z-]+): (#[0-9a-f]{3,6});/g)].map((m) => [m[1]!, m[2]!]),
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

  it("keeps primary text and the main buttons at 7:1 or better", () => {
    for (const theme of [base, sun]) {
      expect(contrast(theme["text"]!, theme["bg"]!)).toBeGreaterThanOrEqual(7);
      expect(contrast(theme["text"]!, theme["card"]!)).toBeGreaterThanOrEqual(7);
      expect(contrast(theme["muted"]!, theme["bg"]!)).toBeGreaterThanOrEqual(7);
      expect(contrast(theme["on-accent"]!, theme["accent"]!)).toBeGreaterThanOrEqual(7);
      expect(contrast(theme["on-go"]!, theme["go"]!)).toBeGreaterThanOrEqual(7);
      expect(contrast(theme["on-stop"]!, theme["stop"]!)).toBeGreaterThanOrEqual(7);
      expect(contrast(theme["error"]!, theme["card"]!)).toBeGreaterThanOrEqual(7);
      expect(contrast(theme["warn-text"]!, theme["warn-bg"]!)).toBeGreaterThanOrEqual(7);
    }
  });

  it("keeps borders and focus rings at 3:1 against the page", () => {
    for (const theme of [base, sun]) {
      expect(contrast(theme["line"]!, theme["bg"]!)).toBeGreaterThanOrEqual(3);
      expect(contrast(theme["focus"]!, theme["bg"]!)).toBeGreaterThanOrEqual(3);
    }
  });

  it("measures contrast the standard way", () => {
    expect(contrast("#000000", "#ffffff")).toBeCloseTo(21, 0);
    expect(contrast("#777777", "#ffffff")).toBeLessThan(7);
  });
});
