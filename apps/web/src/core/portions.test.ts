import { describe, expect, it } from "vitest";
import { groupByPart, splitWords } from "./portions";

const line = (part_id: string, qty: number, amount_paise = qty * 100) => ({
  part_id,
  qty,
  amount_paise,
});

describe("groupByPart", () => {
  it("adds the portions of one part into one row and keeps the portions", () => {
    const [group] = groupByPart([line("PT-01", 2), line("PT-01", 1), line("PT-01", 1)]);
    expect(group?.line.qty).toBe(4);
    expect(group?.line.amount_paise).toBe(400);
    expect(group?.portions.map((p) => p.qty)).toEqual([2, 1, 1]);
  });

  it("leaves different parts as different rows, in order", () => {
    const groups = groupByPart([line("A", 1), line("B", 2), line("A", 3)]);
    expect(groups.map((g) => [g.line.part_id, g.line.qty])).toEqual([
      ["A", 4],
      ["B", 2],
    ]);
  });

  it("does not change a part that has one portion", () => {
    const only = line("A", 5);
    expect(groupByPart([only])[0]?.line).toEqual(only);
  });
});

describe("splitWords", () => {
  it("says how many from each place, in order", () => {
    const words = splitWords(
      [line("A", 2), line("A", 1)],
      (qty) => String(qty),
      () => "x",
    );
    expect(words).toBe("2 x · 1 x");
  });

  it("drops the place when there is none", () => {
    expect(splitWords([line("A", 2)], String, () => "")).toBe("2");
  });
});
