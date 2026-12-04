import { existsSync, readFileSync } from "node:fs";
import { resolve } from "node:path";
import { describe, expect, it } from "vitest";

const root = resolve(import.meta.dirname, "../..");
const read = (file: string) => readFileSync(resolve(root, file), "utf8");

describe("self-hosted font", () => {
  it("ships Inter and its licence with the app", () => {
    expect(existsSync(resolve(root, "src/assets/fonts/inter-latin-wght-normal.woff2"))).toBe(true);
    expect(read("src/assets/fonts/Inter-OFL-LICENSE.txt")).toContain("SIL Open Font License");
  });

  it("never calls a font CDN", () => {
    for (const file of ["index.html", "src/styles/fonts.css", "src/styles/tokens.css"]) {
      expect(read(file), file).not.toMatch(/https?:\/\//);
    }
  });

  it("puts Inter first and keeps the Hindi and Telugu fallbacks", () => {
    const font = /--font:\s*([^;]+);/.exec(read("src/styles/tokens.css"))![1]!;
    expect(font.trimStart().startsWith('"Inter Variable"')).toBe(true);
    expect(font).toContain("Noto Sans Devanagari");
    expect(font).toContain("Noto Sans Telugu");
  });

  it("uses no bold 700 weight", () => {
    for (const file of ["base", "components", "tech", "manager", "ops", "tokens"]) {
      expect(read(`src/styles/${file}.css`), file).not.toMatch(/font-weight:\s*(700|800|900|bold)/);
    }
  });
});
