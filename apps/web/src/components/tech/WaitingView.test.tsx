import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { copyFor } from "../../core/copy";
import { toDraftModel } from "../../core/draftModel";
import { draft } from "../../test/fakes";
import { WaitingView } from "./WaitingView";

const waiting = toDraftModel(
  draft({
    phase: "AWAITING_APPROVAL",
    findings: [{ rule: "R04", severity: "warn", code: "REPEAT_REPAIR", message: "x" }],
  }),
);
const copy = copyFor("en");

describe("WaitingView", () => {
  it("shows the reason a person is needed and the time waited", () => {
    render(<WaitingView draft={waiting} copy={copy} seconds={75} />);
    expect(screen.getByText("This part was replaced recently.")).toBeInTheDocument();
    expect(screen.getByText("1:15")).toBeInTheDocument();
    expect(screen.getByText("I will tell you when the manager answers.")).toBeInTheDocument();
  });

  it("is marked never to fade", () => {
    const { container } = render(<WaitingView draft={waiting} copy={copy} seconds={0} />);
    expect(container.querySelector("[data-never-fade='true']")).not.toBeNull();
  });

  it("says there is no answer yet after two minutes, and not before", () => {
    const { rerender } = render(<WaitingView draft={waiting} copy={copy} seconds={119} />);
    expect(screen.queryByText("No answer yet.")).not.toBeInTheDocument();
    rerender(<WaitingView draft={waiting} copy={copy} seconds={120} />);
    expect(screen.getByText("No answer yet.")).toBeInTheDocument();
  });

  it("offers another job while waiting", async () => {
    const other = vi.fn();
    render(<WaitingView draft={waiting} copy={copy} seconds={5} onOtherJob={other} />);
    await userEvent.click(screen.getByRole("button", { name: "Other job" }));
    expect(other).toHaveBeenCalled();
  });
});
