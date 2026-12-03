import { describe, expect, it } from "vitest";
import { formatRupees, formatRupeesShort } from "./money";

describe("formatRupees", () => {
  it("shows paise as rupees with two decimals", () => {
    expect(formatRupees(0)).toBe("₹0.00");
    expect(formatRupees(5)).toBe("₹0.05");
    expect(formatRupees(420000)).toBe("₹4,200.00");
  });

  it("groups digits the Indian way", () => {
    expect(formatRupees(123456789)).toBe("₹12,34,567.89");
  });

  it("keeps the sign on negative amounts", () => {
    expect(formatRupees(-250)).toBe("-₹2.50");
  });

  it("refuses anything that is not an integer", () => {
    expect(() => formatRupees(10.5)).toThrow(RangeError);
    expect(() => formatRupees(Number.NaN)).toThrow(RangeError);
  });
});

describe("formatRupeesShort", () => {
  it("drops .00 for whole rupees", () => {
    expect(formatRupeesShort(960000)).toBe("₹9,600");
    expect(formatRupeesShort(0)).toBe("₹0");
    expect(formatRupeesShort(-640000)).toBe("-₹6,400");
  });

  it("keeps paise when they are not zero", () => {
    expect(formatRupeesShort(960050)).toBe("₹9,600.50");
    expect(formatRupeesShort(5)).toBe("₹0.05");
  });

  it("refuses a non-integer like formatRupees", () => {
    expect(() => formatRupeesShort(1.5)).toThrow(RangeError);
  });
});
