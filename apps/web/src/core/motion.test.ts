import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { describe, expect, it } from "vitest";

const read = (file: string) =>
  readFileSync(resolve(import.meta.dirname, "../styles", file), "utf8");
const tokens = read("tokens.css");
const components = read("components.css");

describe("motion tokens and rules", () => {
  it("defines the control, arrival and exit tiers", () => {
    for (const token of [
      "--dur-control: 160ms",
      "--dur-arrival: 560ms",
      "--dur-exit: 200ms",
      "--ease-arrival: cubic-bezier(0.16, 1, 0.3, 1)",
      "--ease-exit: cubic-bezier(0.4, 0, 1, 1)",
      "--dur-scrim: 240ms",
      "--stagger: 50ms",
    ]) {
      expect(tokens).toContain(token);
    }
  });

  it("staggers at most nine blocks of 50 ms, so the last starts by 450 ms after the first", () => {
    expect(components).toContain("min(var(--block, 0), 9) * var(--stagger)");
  });

  it("animates only opacity and transform in the sheet and arrival keyframes", () => {
    for (const name of [
      "sheet-in",
      "sheet-out",
      "sheet-block",
      "sheet-scrim-in",
      "sheet-scrim-out",
    ]) {
      const body = new RegExp(`@keyframes ${name} \\{([\\s\\S]*?)\\n\\}`).exec(components)![1]!;
      const props = [...body.matchAll(/([a-z-]+):/g)].map((m) => m[1]);
      for (const prop of props) expect(["opacity", "transform"]).toContain(prop);
    }
  });

  it("falls back to an 80 ms opacity fade when motion is reduced", () => {
    const media = components.slice(
      components.indexOf(
        "@media (prefers-reduced-motion: reduce)",
        components.indexOf("sheet-block"),
      ),
    );
    expect(media).toContain("var(--dur-instant) linear both !important");
  });

  it("never fades a pending decision", () => {
    expect(components).toMatch(/\[data-never-fade\][\s\S]*animation: none !important/);
  });
});
