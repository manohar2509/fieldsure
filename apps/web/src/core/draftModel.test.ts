import { describe, expect, it } from "vitest";
import type { DraftView } from "./api";
import { diffLines, toDraftModel } from "./draftModel";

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
      line_kind: "part",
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
      line_kind: "part",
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

  it("gives the technician kilos, whole rupees and the source id", () => {
    const model = toDraftModel(
      view({
        lines: [{ ...view().lines[0]!, warehouse_id: "V-17", qty: 2500, amount_paise: 800000 }],
        total_paise: 800000,
      }),
    );
    expect(model.lines[0]).toMatchObject({
      qtyText: "2.5 kg",
      amountShort: "₹8,000",
      warehouseId: "V-17",
      coverageCode: "excluded",
    });
    expect(model.totalShort).toBe("₹8,000");
  });

  it("reads the finding codes and a voided approval", () => {
    const model = toDraftModel(
      view({
        findings: [
          { rule: "R08", severity: "warn", code: "TECH_CAP_EXCEEDED", message: "x" },
          { rule: "R07", severity: "block", message: "no code" },
        ],
        approvals: [
          {
            version: 2,
            canonical_hash: "a",
            decision: "approved",
            superseded: true,
            manager_id: "M-03",
            decided_at: "2026-12-03T10:00:00Z",
          },
        ],
      }),
    );
    expect(model.findingCodes).toEqual(["TECH_CAP_EXCEEDED"]);
    expect(model.voidedApproval).toBe(true);
    expect(model.lastDecision).toBeNull();
    expect(toDraftModel(view()).voidedApproval).toBe(false);
  });

  it("takes the newest decision by time, not by position", () => {
    const decision = (decision: string, decided_at: string) => ({
      version: 3,
      canonical_hash: "a",
      decision,
      superseded: false,
      manager_id: "M-03",
      decided_at,
    });
    const model = toDraftModel(
      view({
        approvals: [
          decision("rejected", "2026-12-03T10:05:00Z"),
          decision("approved", "2026-12-03T10:00:00Z"),
        ],
      }),
    );
    expect(model.lastDecision).toBe("rejected");
  });
});

describe("diffLines", () => {
  const rows = (over: Partial<DraftView> = {}) => toDraftModel(view(over)).lines;

  it("marks nothing when the lines are the same", () => {
    const { marks, removed } = diffLines(rows(), rows());
    expect(marks.size).toBe(0);
    expect(removed).toEqual([]);
  });

  it("marks a changed quantity, an added line and a removed line", () => {
    const before = rows();
    const after = rows({
      lines: [
        { ...view().lines[0]!, qty: 2000, amount_paise: 640000 },
        { ...view().lines[1]!, part_id: "NEW-1", name: "New part" },
      ],
    });
    const { marks, removed } = diffLines(before, after);
    expect(marks.get("RF-410A")).toBe("changed");
    expect(marks.get("NEW-1")).toBe("added");
    expect(removed.map((l) => l.partId)).toEqual(["PT-01"]);
  });
});

describe("a part split across sources (S1d)", () => {
  const split = (): DraftView => {
    const base = view();
    const gas = base.lines[0]!;
    return {
      ...base,
      lines: [
        gas,
        { ...base.lines[1]!, qty: 2, warehouse_id: "V-17", billable: true, amount_paise: 800 },
        {
          ...base.lines[1]!,
          qty: 1,
          warehouse_id: "PROCUREMENT",
          billable: true,
          amount_paise: 400,
        },
      ],
    };
  };

  it("shows one row for the part with the total and every portion", () => {
    const model = toDraftModel(split());
    expect(model.lines).toHaveLength(2);
    const part = model.lines[1]!;
    expect(part.qty).toBe(3);
    expect(part.warehouseId).toBeNull();
    expect(part.portions.map((p) => [p.warehouseId, p.qty])).toEqual([
      ["V-17", 2],
      ["PROCUREMENT", 1],
    ]);
  });

  it("keeps a one-source part as one portion with its source", () => {
    const part = toDraftModel(view()).lines[1]!;
    expect(part.portions).toHaveLength(1);
  });

  it("marks a changed split as a change to that part", () => {
    const before = toDraftModel(split()).lines;
    const moved = split();
    moved.lines[1] = { ...moved.lines[1]!, warehouse_id: "DEPOT-MADHAPUR" };
    const diff = diffLines(before, toDraftModel(moved).lines);
    expect(diff.marks.get("PT-01")).toBe("changed");
    expect(diffLines(before, toDraftModel(split()).lines).marks.size).toBe(0);
  });
});
