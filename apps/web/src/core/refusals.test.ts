import { describe, expect, it } from "vitest";
import { markNumbers, refusalView } from "./refusals";

describe("refusalView", () => {
  it("treats a clarify or a quantity conflict as not sure", () => {
    expect(refusalView("CLARIFY")).toEqual({ kind: "unsure" });
    expect(refusalView("QTY_OUT_OF_RANGE")).toEqual({ kind: "unsure" });
  });

  it("groups blocked cases", () => {
    expect(refusalView("STALE_VERSION")).toEqual({ kind: "blocked", key: "stale" });
    expect(refusalView("STALE_TURN")).toEqual({ kind: "blocked", key: "stale" });
    expect(refusalView("DUPLICATE_OPERATION")).toEqual({ kind: "blocked", key: "duplicate" });
    expect(refusalView("INSUFFICIENT_STOCK")).toEqual({ kind: "blocked", key: "stock" });
    expect(refusalView("ILLEGAL_STATE")).toEqual({ kind: "blocked", key: "state" });
  });

  it("shows nothing for a code the technician cannot act on", () => {
    expect(refusalView("FORBIDDEN")).toBeNull();
    expect(refusalView("")).toBeNull();
  });
});

describe("markNumbers", () => {
  it("marks digits and spoken numbers and keeps the rest", () => {
    expect(markNumbers("R410A 25 kilo gas")).toEqual([
      { text: "R", number: false },
      { text: "410", number: true },
      { text: "A ", number: false },
      { text: "25", number: true },
      { text: " kilo gas", number: false },
    ]);
    const words = markNumbers("teen kilo gas");
    expect(words[0]).toEqual({ text: "teen", number: true });
  });

  it("returns one plain part when there is no number", () => {
    expect(markNumbers("sensor badlo")).toEqual([{ text: "sensor badlo", number: false }]);
    expect(markNumbers("")).toEqual([]);
  });
});
