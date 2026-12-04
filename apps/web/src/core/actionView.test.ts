import { describe, expect, it } from "vitest";
import { kindLabel, refusalLine, tone } from "./actionView";
import type { AgentAction } from "./api";

const row = (over: Partial<AgentAction> = {}): AgentAction => ({
  seq: 1,
  at: "2026-12-05T10:00:00Z",
  kind: "decision",
  outcome: "allowed",
  summary: "x",
  code: null,
  reason: null,
  version: null,
  ...over,
});

describe("action rows", () => {
  it("labels each kind in plain words", () => {
    expect(kindLabel(row({ kind: "heard" }))).toBe("Heard");
    expect(kindLabel(row({ kind: "tool_call" }))).toBe("Agent asked");
    expect(kindLabel(row({ kind: "erp" }))).toBe("Office system");
  });

  it("marks a refusal as stop and an allowed step as ok", () => {
    expect(tone(row({ outcome: "refused" }))).toBe("stop");
    expect(tone(row())).toBe("ok");
    expect(tone(row({ kind: "human", outcome: "info" }))).toBe("warn");
    expect(tone(row({ kind: "heard", outcome: "info" }))).toBe("neutral");
  });

  it("says why a refusal happened, with the code", () => {
    expect(
      refusalLine(
        row({
          outcome: "refused",
          code: "INSUFFICIENT_STOCK",
          reason: "there is not enough stock",
        }),
      ),
    ).toBe("Refused: there is not enough stock (INSUFFICIENT_STOCK)");
  });

  it("has no refusal line for a step that was allowed", () => {
    expect(refusalLine(row())).toBeNull();
  });
});
