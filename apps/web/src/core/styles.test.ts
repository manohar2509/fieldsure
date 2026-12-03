import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { describe, expect, it } from "vitest";

const css = readFileSync(resolve(import.meta.dirname, "../styles.css"), "utf8");
const html = readFileSync(resolve(import.meta.dirname, "../../index.html"), "utf8");

const rule = (selector: string): string => {
  const start = css.indexOf(`${selector} {`);
  return start < 0 ? "" : css.slice(start, css.indexOf("}", start));
};

describe("touch targets and layout rules in the stylesheet", () => {
  it("makes buttons at least 56 px and the main action at least 72 px", () => {
    expect(rule("button,\nselect")).toContain("min-height: 3.5rem");
    expect(rule("button.primary")).toContain("min-height: 4.5rem");
    expect(css).toMatch(/:root \{[^}]*font-size: 18px/);
  });

  it("keeps neighbouring controls at least 12 px apart", () => {
    expect(rule(".row,\n.actions,\n.action-row")).toContain("gap: 0.75rem");
    expect(rule(".action-bar")).toContain("gap: 0.75rem");
  });

  it("lets the manager card shrink inside a phone width instead of overflowing", () => {
    expect(rule("main.manager > *")).toContain("min-width: 0");
    expect(rule("main.manager")).toContain("minmax(0, 1fr)");
    expect(rule(".manager-card .card")).toContain("overflow-wrap: anywhere");
  });

  it("pins the technician action bar clear of the home indicator and scrolls inside the middle", () => {
    expect(rule("main.tech")).toContain("100dvh");
    expect(rule(".tech-scroll")).toContain("overflow-y: auto");
    expect(rule(".action-bar")).toContain("env(safe-area-inset-bottom)");
  });

  it("separates Reject from Approve by at least 24 px", () => {
    expect(rule(".decision")).toContain("gap: 1.5rem");
  });

  it("sets the viewport, theme colour and a language on the page", () => {
    expect(html).toContain("viewport-fit=cover");
    expect(html).toContain('name="theme-color"');
    expect(html).toContain('lang="en"');
  });

  it("respects reduced motion", () => {
    expect(css).toContain("prefers-reduced-motion: reduce");
  });
});
