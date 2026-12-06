import { describe, expect, it } from "vitest";
import type { JobContext } from "./api";
import { partsToCollect, partsWaiting, waitingRange, type SourceKind } from "./techStage";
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

describe("parts waiting for the office", () => {
  const base = {
    status: "authorised",
    reservation_lines: [
      { fulfilment: "ordered", remaining_qty: 1, name: "Sensor", eta_days_min: 2, eta_days_max: 3 },
      { fulfilment: "received", remaining_qty: 1, name: "Gas", eta_days_min: 1, eta_days_max: 5 },
      { fulfilment: null, remaining_qty: 1, name: "Van part" },
    ],
  } as unknown as JobContext;
  it("lists only procurement parts that have not arrived, with their range", () => {
    const waiting = partsWaiting(base);
    expect(waiting).toEqual([{ name: "Sensor", min: 2, max: 3 }]);
    expect(waitingRange(waiting)).toEqual({ min: 2, max: 3 });
  });
  it("lists nothing when the job is not authorised or every part arrived", () => {
    expect(partsWaiting({ ...base, status: "completed" })).toEqual([]);
    expect(waitingRange([])).toBeNull();
  });
});
