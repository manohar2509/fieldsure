import { describe, expect, it } from "vitest";
import { addRow, MAX_TRACE_ROWS, toTraceRow } from "./trace";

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
});
