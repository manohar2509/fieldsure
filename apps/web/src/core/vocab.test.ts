import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { describe, expect, it } from "vitest";
import { ERROR_CODES, EVENT_NAMES, PHASES, TOOL_NAMES } from "./vocab";

const core = (path: string) =>
  readFileSync(resolve(import.meta.dirname, "../../../../services/core", path), "utf8");

// Values of `NAME = "value"` lines inside one `class` block.
function classValues(source: string, className: string): string[] {
  const block = source.split(new RegExp(`^class ${className}\\b.*$`, "m"))[1] ?? "";
  const body = block.split(/^class /m)[0] ?? "";
  return [...body.matchAll(/^\s+[A-Z0-9_]+ = "([^"]+)"/gm)].map((m) => m[1] as string);
}

describe("Core vocabulary", () => {
  it("event names equal domain/events.py", () => {
    const names = classValues(core("domain/events.py"), "Event");
    expect(names.length).toBeGreaterThan(0);
    expect([...EVENT_NAMES]).toEqual(names);
  });

  it("phases equal domain/state/phase.py", () => {
    expect([...PHASES]).toEqual(classValues(core("domain/state/phase.py"), "Phase"));
  });

  it("error codes equal domain/contracts.py", () => {
    expect([...ERROR_CODES]).toEqual(classValues(core("domain/contracts.py"), "ErrorCode"));
  });

  it("tool names equal TOOL_NAMES in domain/contracts.py", () => {
    const block = core("domain/contracts.py").split("TOOL_NAMES = (")[1]?.split(")")[0] ?? "";
    const names = [...block.matchAll(/"([a-z_]+)"/g)].map((m) => m[1]);
    expect([...TOOL_NAMES]).toEqual(names);
  });
});
