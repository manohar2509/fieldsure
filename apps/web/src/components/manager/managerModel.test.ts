import { describe, expect, it } from "vitest";
import { copyFor } from "../../core/copy";
import { approval } from "../../test/fakes";
import {
  describeChange,
  identity,
  NOTE_MAX,
  overSentences,
  partSourceWords,
  reasonChips,
  reasonGroups,
  rejectionNote,
  sourceWords,
} from "./managerModel";

const en = copyFor("en");
const hi = copyFor("hi-en");

const withCaps = (over: Record<string, number>) => {
  const base = approval();
  return approval({ caps: { ...base.caps, ...over } });
};

describe("reasonChips", () => {
  it("puts a crossed limit first, from the server's over figures", () => {
    const chips = reasonChips(
      en,
      withCaps({ over_tech_paise: 340000, over_client_paise: 100 }),
      "Ravi",
    );
    expect(chips.map((chip) => chip.text)).toEqual([
      "Over Ravi's limit",
      "Over the client's limit",
    ]);
    expect(chips[1]?.tone).toBe("stop");
  });

  it("says nothing about a limit the server did not report as crossed", () => {
    const chips = reasonChips(en, withCaps({ over_tech_paise: 0, over_client_paise: 0 }), "Ravi");
    expect(chips).toEqual([]);
  });

  it("gives one chip per kind of finding, even when several parts raise it", () => {
    const repeat = {
      rule: "R06" as const,
      severity: "warn" as const,
      code: "REPEAT_REPAIR" as const,
      message: "x",
      options: [],
    };
    const item = withCaps({ over_tech_paise: 0 });
    item.reasons = [
      repeat,
      { ...repeat, message: "y" },
      { ...repeat, code: "NOT_COVERED" as const },
    ];
    expect(reasonChips(en, item, "Ravi").map((chip) => chip.key)).toEqual(["repeat", "coverage"]);
  });

  it("speaks the manager's language", () => {
    expect(reasonChips(hi, withCaps({ over_tech_paise: 1 }), "Ravi")[0]?.text).toBe(
      "Ravi ki limit se zyada",
    );
  });
});

describe("overSentences", () => {
  it("says how far over each limit, with the amounts the server sent", () => {
    expect(overSentences(en, withCaps({ over_tech_paise: 340000 }), "Ravi")).toEqual([
      "₹3,400 over Ravi's limit of ₹3,000",
    ]);
    expect(
      overSentences(en, withCaps({ over_tech_paise: 340000, over_client_paise: 50000 }), "Ravi"),
    ).toEqual(["₹3,400 over Ravi's limit of ₹3,000", "₹500 over the client's limit of ₹8,000"]);
  });

  it("says within both limits when neither is crossed", () => {
    expect(
      overSentences(en, withCaps({ over_tech_paise: 0, over_client_paise: 0 }), "Ravi"),
    ).toEqual(["Within both limits"]);
  });
});

describe("describeChange", () => {
  const before = approval();
  const line = before.lines[0]!;

  it("names a changed quantity, an added line and a removed line", () => {
    const after = approval({
      version: 3,
      lines: [
        { ...line, qty: 1000 },
        { ...line, part_id: "EV-01", name: "Expansion valve", unit: "pc", qty: 1 },
      ],
    });
    expect(describeChange(en, before, after)).toEqual([
      "R410A refrigerant gas 2 kg → 1 kg",
      "Added Expansion valve",
    ]);
    expect(describeChange(en, after, approval({ version: 4, lines: [after.lines[1]!] }))).toEqual([
      "Removed R410A refrigerant gas",
    ]);
  });

  it("is empty when nothing about the lines changed", () => {
    expect(describeChange(en, before, approval({ version: 3 }))).toEqual([]);
  });
});

describe("sourceWords", () => {
  it("uses the kind the server sent and never the raw warehouse id", () => {
    const line = approval().lines[0]!;
    expect(sourceWords(en, { ...line, warehouse_kind: "van", warehouse_id: "V-17" })).toBe(
      "from van",
    );
    expect(sourceWords(en, { ...line, warehouse_kind: "depot" })).toBe("from depot");
    expect(sourceWords(en, { ...line, warehouse_kind: "procurement" })).toBe("to be ordered");
    expect(sourceWords(en, { ...line, warehouse_kind: null, warehouse_id: "V-17" })).toBe("");
  });
});

describe("rejectionNote", () => {
  it("joins the chosen reason and the manager's words", () => {
    expect(rejectionNote("Quantity too high", "  check the gauge ")).toBe(
      "Quantity too high · check the gauge",
    );
    expect(rejectionNote("Quantity too high", "")).toBe("Quantity too high");
    expect(rejectionNote(null, "own words")).toBe("own words");
    expect(rejectionNote(null, "   ")).toBe("");
  });

  it("stays within the note limit the server enforces", () => {
    expect(rejectionNote("Quantity too high", "x".repeat(500))).toHaveLength(NOTE_MAX);
  });
});

describe("reasonGroups", () => {
  it("shows a part replaced on several jobs as one sentence with each job under it", () => {
    const repeat = {
      rule: "R06" as const,
      severity: "warn" as const,
      code: "REPEAT_REPAIR" as const,
      options: [],
    };
    const item = approval({
      reasons: [
        { ...repeat, message: "EV-01 was replaced on WO-4525, 3 days ago" },
        { ...repeat, message: "EV-01 was replaced on WO-4531, 51 days ago" },
        {
          rule: "R08" as const,
          severity: "warn" as const,
          code: "TECH_CAP_EXCEEDED" as const,
          message: "x",
          options: [],
        },
      ],
    });
    const groups = reasonGroups(en, item, "Ravi");
    expect(groups.map((group) => group.text)).toEqual([
      "This part was replaced recently",
      "The charge is more than Ravi's limit",
    ]);
    expect(groups[0]?.evidence).toHaveLength(2);
    expect(groups[1]?.evidence).toEqual([]);
  });
});

describe("identity", () => {
  it("changes with the version and the hash, so a change is a new request", () => {
    expect(identity(approval())).not.toBe(identity(approval({ version: 3 })));
    expect(identity(approval())).not.toBe(identity(approval({ canonical_hash: "other" })));
  });
});

describe("a part split across sources (S1d)", () => {
  const item = () => {
    const base = approval();
    const line = base.lines[0]!;
    return {
      ...base,
      lines: [
        { ...line, qty: 2, warehouse_kind: "van" as const },
        { ...line, qty: 1, warehouse_kind: "procurement" as const },
      ],
    };
  };

  it("names each source with its quantity", () => {
    const { lines } = item();
    expect(partSourceWords(en, lines, String)).toBe("2 from van · 1 to be ordered");
    expect(partSourceWords(hi, lines, String)).toBe("2 van se · 1 mangwana hai");
  });

  it("uses the plain source for a part with one portion", () => {
    expect(partSourceWords(en, [item().lines[0]!], String)).toBe("from van");
  });

  it("does not report a split as a change in quantity", () => {
    const before = item();
    const after = { ...item(), version: 2 };
    expect(describeChange(en, before, after)).toEqual([]);
    const more = { ...after, lines: [{ ...after.lines[0]!, qty: 3 }, after.lines[1]!] };
    expect(describeChange(en, before, more)).toHaveLength(1);
  });
});
