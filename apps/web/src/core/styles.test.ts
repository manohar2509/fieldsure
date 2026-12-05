import { readdirSync, readFileSync } from "node:fs";
import { resolve } from "node:path";
import { describe, expect, it } from "vitest";

const dir = resolve(import.meta.dirname, "../styles");
const file = (name: string) => readFileSync(resolve(dir, name), "utf8");
const css = readdirSync(dir)
  .filter((name) => name.endsWith(".css") && name !== "index.css")
  .map(file)
  .join("\n");
const html = readFileSync(resolve(import.meta.dirname, "../../index.html"), "utf8");

const rule = (selector: string): string => {
  const start = css.indexOf(`${selector} {`);
  return start < 0 ? "" : css.slice(start, css.indexOf("}", start));
};

describe("touch targets and layout rules in the stylesheet", () => {
  it("makes the technician's main action at least 72 px and its controls at least 48 px", () => {
    expect(rule(".density-comfortable")).toContain("--primary-h: 4.5rem");
    expect(rule(".density-comfortable")).toContain("--control-h: 3rem");
    expect(rule("button.primary")).toContain("min-height: var(--primary-h)");
    expect(rule("button")).toContain("min-height: var(--control-h)");
  });

  it("keeps manager and ops compact: controls under 40 px, the main action at least 44 px", () => {
    const root = rule(":root");
    expect(root).toContain("--control-h: 2.25rem");
    expect(root).toContain("--primary-h: 2.75rem");
  });

  it("keeps neighbouring controls at least 12 px apart", () => {
    expect(rule(".row,\n.actions")).toContain("gap: var(--s-3)");
    expect(rule(".action-bar")).toContain("gap: var(--s-3)");
  });

  it("lets the manager card shrink inside a phone width instead of overflowing", () => {
    expect(rule("main.manager > *")).toContain("min-width: 0");
    expect(rule("main.manager")).toContain("minmax(0, 1fr)");
    expect(rule(".mgr-row-title")).toContain("overflow-wrap: anywhere");
  });

  it("lets grid children of the ops pages shrink so a wide cell cannot widen the page", () => {
    expect(rule(".ops-grid > *")).toContain("min-width: 0");
    expect(rule(".ops-detail > *")).toContain("min-width: 0");
    expect(rule(".team-layout > *")).toContain("min-width: 0");
    expect(rule(".card")).toContain("min-width: 0");
  });

  it("pins the technician action bar clear of the home indicator and scrolls inside the middle", () => {
    expect(rule(".app-shell-phone")).toContain("100dvh");
    expect(rule(".tech-scroll")).toContain("overflow-y: auto");
    expect(rule(".action-bar")).toContain("env(safe-area-inset-bottom)");
  });

  it("pins the decision bar under the request and keeps Reject apart from Approve", () => {
    expect(rule(".mgr-bar")).toContain("position: sticky");
    expect(rule(".mgr-bar")).toContain("var(--s-6)");
    expect(rule(".mgr-bar")).toContain("env(safe-area-inset-bottom)");
  });

  it("never scrolls a table sideways", () => {
    expect(css).not.toMatch(/overflow-x:\s*(auto|scroll)/);
  });

  it("sets the viewport, theme colour and a language on the page", () => {
    expect(html).toContain("viewport-fit=cover");
    expect(html).toContain('name="theme-color"');
    expect(html).toContain('lang="en"');
  });

  it("respects reduced motion", () => {
    expect(css).toContain("prefers-reduced-motion: reduce");
  });

  it("uses tabular numerals for money and quantities and has Devanagari and Telugu fallbacks", () => {
    expect(rule(".num,\n.money,\n.tnum")).toContain("tabular-nums");
    const tokens = file("tokens.css");
    expect(tokens).toContain("Noto Sans Devanagari");
    expect(tokens).toContain("Noto Sans Telugu");
    expect(tokens).toContain("Nirmala UI");
  });
});

describe("technician screens: targets and motion", () => {
  it("keeps job cards and the claim button at 48 px or more", () => {
    expect(rule(".job-card")).toContain("min-height: 5rem");
    expect(rule(".pool-card button")).toContain("min-height: 3rem");
  });

  it("has all motion in CSS and cancels it for reduced motion", () => {
    const base = file("base.css");
    const reduced = base.slice(base.indexOf("prefers-reduced-motion: reduce"));
    expect(reduced).toContain("animation: none !important");
    expect(reduced).toContain("transition: none !important");
  });

  it("animates a changed line with opacity and transform only", () => {
    const start = css.indexOf("@keyframes line-in");
    const frames = css.slice(start, css.indexOf("\n}\n", start));
    expect(frames).toMatch(/opacity/);
    expect(frames).toMatch(/transform/);
    expect(frames).not.toMatch(/height|width|top|left|margin/);
  });

  it("marks a changed line with a background that does not depend on the animation", () => {
    expect(rule(".order-line.line-changed,\n.order-line.line-added")).toContain(
      "background: var(--accent-tint)",
    );
  });
});
