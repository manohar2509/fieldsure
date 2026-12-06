import { describe, expect, it } from "vitest";
import { partsToCollect, type SourceKind } from "./techStage";
import { context } from "../test/fakes";

const line = (over: Record<string, unknown>) => ({
  reservation_id: "R1",
  original_operation_id: "OP-1",
  original_line_no: 1,
  part_id: "PT-01",
  name: "Pressure transducer",
  unit: "pc" as const,
  warehouse_id: "DEPOT-MADHAPUR",
  qty: 1,
  remaining_qty: 1,
  issued_qty: 0,
  dispatched_qty: 0,
  reserve: true,
  rate_paise: 100,
  billable: false,
  ...over,
});
const kinds: Record<string, SourceKind> = { "DEPOT-MADHAPUR": "depot", "V-17": "van" };
const withLines = (...lines: ReturnType<typeof line>[]) => ({
  ...context(),
  reservation_lines: lines,
});

describe("partsToCollect", () => {
  it("lists a depot part that is reserved and not yet collected", () => {
    expect(partsToCollect(withLines(line({})), kinds)).toEqual(["Pressure transducer"]);
  });

  it("lists nothing for a van part, a collected part, a procurement part or no job", () => {
    expect(partsToCollect(withLines(line({ warehouse_id: "V-17" })), kinds)).toEqual([]);
    expect(partsToCollect(withLines(line({ dispatched_qty: 1 })), kinds)).toEqual([]);
    expect(partsToCollect(withLines(line({ reserve: false })), kinds)).toEqual([]);
    expect(partsToCollect(withLines(line({ remaining_qty: 0 })), kinds)).toEqual([]);
    expect(partsToCollect(null, kinds)).toEqual([]);
  });
});
