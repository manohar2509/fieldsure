import { describe, expect, it } from "vitest";
import { addRow, fromRecent, MAX_TRACE_ROWS, sentence, toTraceRow } from "./trace";
import { EVENT_NAMES } from "./vocab";

describe("trace rows", () => {
  it("carries the name, correlation id, version and time", () => {
    const local = new Date(2026, 11, 3, 9, 5, 7, 42);
    const row = toTraceRow(1, {
      event: "draft.patched",
      work_order_id: "WO-4412",
      correlation_id: "c-1",
      version: 2,
      ts: local.toISOString(),
    });
    expect(row).toEqual({
      id: 1,
      name: "draft.patched",
      sentence: "The order was changed (version 2)",
      workOrderId: "WO-4412",
      correlationId: "c-1",
      version: 2,
      time: "09:05:07.042",
    });
  });

  it("leaves missing fields empty", () => {
    expect(toTraceRow(2, { event: "cost.sample" })).toMatchObject({
      correlationId: "",
      version: null,
      time: "",
    });
  });

  it("keeps the newest rows first and bounds the list", () => {
    let rows = [] as ReturnType<typeof toTraceRow>[];
    for (let i = 0; i < MAX_TRACE_ROWS + 5; i++) rows = addRow(rows, toTraceRow(i, { event: "x" }));
    expect(rows).toHaveLength(MAX_TRACE_ROWS);
    expect(rows[0]?.id).toBe(MAX_TRACE_ROWS + 4);
  });

  it("has a plain sentence for every event name, and keeps the raw name for hover", () => {
    for (const name of EVENT_NAMES) {
      const text = sentence({ event: name });
      expect(text, name).not.toBe(name);
      expect(text.length, name).toBeGreaterThan(10);
      expect(toTraceRow(1, { event: name }).name).toBe(name);
    }
  });

  it("tells a manager's yes from a no", () => {
    expect(sentence({ event: "approval.decided", version: 5, decision: "approved" })).toBe(
      "The manager approved (version 5)",
    );
    expect(sentence({ event: "approval.decided", version: 5, decision: "rejected" })).toBe(
      "The manager said no (version 5)",
    );
    expect(sentence({ event: "approval.decided" })).toBe("The manager decided");
  });

  it("says why a window closed and why a save was refused", () => {
    const closed = (reason: string) =>
      sentence({ event: "confirmation.window", state: "closed", reason });
    expect(closed("expired")).toMatch(/ran out/);
    expect(closed("superseded")).toMatch(/order changed/);
    expect(sentence({ event: "confirmation.window", state: "armed" })).toMatch(
      /waiting for the confirm words/,
    );
    expect(sentence({ event: "commit.rejected", code: "STALE_VERSION" })).toBe(
      "The save was refused: STALE_VERSION",
    );
  });

  it("shows an unknown event as it came", () => {
    expect(sentence({ event: "something.new" })).toBe("something.new");
  });
});

describe("latency sample sentence", () => {
  it("says how long the agent took", () => {
    expect(sentence({ event: "latency.sample", ms: 1800 })).toBe("The agent replied in 1.8 s");
  });

  it("falls back when the sample has no usable number", () => {
    expect(sentence({ event: "latency.sample", ms: "slow" })).toBe("A timing sample was recorded");
  });
});

describe("fromRecent", () => {
  it("reads a stored decision like a live one, with the day in the time", () => {
    const row = fromRecent(-1, {
      event: "approval.decided",
      work_order_id: "WO-4510",
      correlation_id: "d-1",
      version: 2,
      decision: "rejected",
      at: "2026-12-04T09:12:00Z",
    });
    expect(row).toMatchObject({
      id: -1,
      name: "approval.decided",
      sentence: "The manager said no (version 2)",
      workOrderId: "WO-4510",
      correlationId: "d-1",
    });
    expect(row.time).toMatch(/^4 Dec, \d\d:\d\d$/);
  });

  it("names completion, credit note and cancellation proposals", () => {
    const say = (event: string) => sentence({ event, version: 1 });
    expect(say("draft.completion_proposed")).toBe("A completion was proposed (version 1)");
    expect(say("draft.credit_note_proposed")).toBe("A credit note was proposed (version 1)");
    expect(say("draft.cancel_proposed")).toBe("A cancellation was proposed (version 1)");
  });
});
