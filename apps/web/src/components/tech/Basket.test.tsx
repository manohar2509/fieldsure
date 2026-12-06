import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { copyFor } from "../../core/copy";
import { toDraftModel } from "../../core/draftModel";
import { draft } from "../../test/fakes";
import { Basket } from "./Basket";

const copy = copyFor("en");
const model = (over: Parameters<typeof draft>[0] = {}) => toDraftModel(draft(over));

describe("Basket changes", () => {
  it("marks nothing on the first view of a draft", () => {
    render(<Basket draft={model()} kinds={{}} copy={copy} />);
    expect(screen.queryByText("Changed")).not.toBeInTheDocument();
    expect(screen.queryByText("New")).not.toBeInTheDocument();
  });

  it("marks a changed line with a word and says it once in a status region", () => {
    const first = model({ version: 1 });
    const line = first.lines[0]!;
    const view = draft({ version: 2 });
    view.lines = [{ ...view.lines[0]!, qty: view.lines[0]!.qty + 1000 }, ...view.lines.slice(1)];
    const { rerender } = render(<Basket draft={first} kinds={{}} copy={copy} />);
    rerender(<Basket draft={toDraftModel(view)} kinds={{}} copy={copy} />);
    expect(screen.getAllByText("Changed")).toHaveLength(1);
    expect(screen.getByRole("status")).toHaveTextContent(`Changed: ${line.name}`);
  });

  it("keeps a removed line on screen, struck through and labelled", () => {
    const first = model({ version: 1 });
    const view = draft({ version: 2 });
    const gone = view.lines[0]!;
    view.lines = view.lines.slice(1);
    const { rerender } = render(<Basket draft={first} kinds={{}} copy={copy} />);
    rerender(<Basket draft={toDraftModel(view)} kinds={{}} copy={copy} />);
    expect(screen.getByText("Removed")).toBeInTheDocument();
    expect(screen.getByRole("status")).toHaveTextContent(`Removed: ${gone.name}`);
  });
});

describe("Basket with a part split across sources", () => {
  it("says how many come from each place, in every language", () => {
    const view = draft({ version: 1 });
    const part = view.lines[0]!;
    view.lines = [
      { ...part, qty: 2, warehouse_id: "V-17" },
      { ...part, qty: 1, warehouse_id: "DEPOT-MADHAPUR" },
      { ...part, qty: 1, warehouse_id: "PROCUREMENT" },
    ];
    const kinds = { "V-17": "van", "DEPOT-MADHAPUR": "depot" } as const;
    for (const [lang, van, depot, order] of [
      ["en", "from van", "from depot", "to be ordered"],
      ["hi-en", "van se", "depot se", "mangwana hai"],
      ["te-en", "van nundi", "depot nundi", "order cheyyali"],
    ] as const) {
      const { container, unmount } = render(
        <Basket draft={toDraftModel(view)} kinds={kinds} copy={copyFor(lang)} />,
      );
      const text = container.textContent ?? "";
      expect(text).toContain(`2 g ${van}`);
      expect(text).toContain(`1 g ${depot}`);
      expect(text).toContain(`1 g ${order}`);
      expect(container.querySelectorAll(".order-line")).toHaveLength(1);
      unmount();
    }
  });
});
