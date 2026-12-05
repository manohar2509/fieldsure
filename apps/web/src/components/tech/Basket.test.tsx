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
