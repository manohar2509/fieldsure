import { describe, expect, it } from "vitest";
import { formatQty } from "./units";

describe("formatQty", () => {
  it("shows grams below a kilo and kilos from a kilo up", () => {
    expect(formatQty(0, "g")).toBe("0 g");
    expect(formatQty(999, "g")).toBe("999 g");
    expect(formatQty(1000, "g")).toBe("1 kg");
    expect(formatQty(2500, "g")).toBe("2.5 kg");
    expect(formatQty(3000, "g")).toBe("3 kg");
    expect(formatQty(1250, "g")).toBe("1.25 kg");
    expect(formatQty(12000, "g")).toBe("12 kg");
  });

  it("shows pieces, hours and visits with a singular for one", () => {
    expect(formatQty(1, "pc")).toBe("1 piece");
    expect(formatQty(2, "pc")).toBe("2 pieces");
    expect(formatQty(1, "hr")).toBe("1 hr");
    expect(formatQty(2, "hr")).toBe("2 hrs");
    expect(formatQty(1, "visit")).toBe("1 visit");
    expect(formatQty(3, "visit")).toBe("3 visits");
  });

  it("refuses a fractional quantity instead of rounding it", () => {
    expect(() => formatQty(2.5, "g")).toThrow(RangeError);
  });
});
