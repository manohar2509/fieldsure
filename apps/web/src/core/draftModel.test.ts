import { describe, expect, it } from "vitest";
import type { DraftView } from "./api";
import { toDraftModel } from "./draftModel";

const view = (over: Partial<DraftView> = {}): DraftView => ({
  ok: true,
  draft_id: "D-1",
  work_order_id: "WO-4412",
  kind: "authorise",
  status: "open",
  phase: "DRAFTING",
  version: 3,
  canonical_hash: "0123456789abcdef",
  lines: [
    {
      part_id: "RF-410A",
      name: "R410A refrigerant gas",
      unit: "g",
      qty: 3000,
      billable: true,
      coverage: "excluded",
      rate_paise: 320,
      amount_paise: 960000,
    },
    {
      part_id: "PT-01",
      name: "Pressure transducer",
      unit: "pc",
      qty: 1,
      billable: false,
      coverage: "covered",
      rate_paise: 420000,
      amount_paise: 0,
    },
  ],
  notes: "",
  total_paise: 960000,
  work_order_version: 1,
  estimate_paise: 0,
  findings: [],
  approvals: [],
  allowed_tools: ["apply_draft_patch"],
  ...over,
});

describe("toDraftModel", () => {
  it("formats paise for display and keeps quantities as integers", () => {
    const model = toDraftModel(view());
    expect(model.total).toBe("₹9,600.00");
    expect(model.lines[0]).toMatchObject({
      qty: 3000,
      amount: "₹9,600.00",
      coverage: "Customer pays",
    });
    expect(model.lines[1]).toMatchObject({ amount: "₹0.00", coverage: "Covered by contract" });
  });

  it("shows version and the first eight characters of the hash", () => {
    expect(toDraftModel(view())).toMatchObject({ version: 3, shortHash: "01234567" });
  });

  it("blocks the technician while a manager review is pending", () => {
    const pending = toDraftModel(view({ phase: "AWAITING_APPROVAL" }));
    expect(pending).toMatchObject({ blocking: true, phaseLabel: "Manager review pending" });
    expect(toDraftModel(view()).blocking).toBe(false);
  });

  it("shows an unknown phase as it came, without blocking", () => {
    expect(toDraftModel(view({ phase: "SOMETHING_NEW" }))).toMatchObject({
      phase: null,
      phaseLabel: "SOMETHING_NEW",
      blocking: false,
    });
  });

  it("labels a committed cancellation and its remaining estimate distinctly", () => {
    expect(
      toDraftModel(view({ kind: "cancel", phase: "COMMITTED", remaining_total_paise: 0 })),
    ).toMatchObject({ kind: "cancel", phaseLabel: "Cancellation saved", remainingTotal: "₹0.00" });
  });
});
