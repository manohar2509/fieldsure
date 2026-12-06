import { render, screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { copyFor } from "../../core/copy";
import { StageSteps } from "./StageSteps";

const copy = copyFor("en");

describe("StageSteps", () => {
  it("ticks the steps that are done, rings the current one and leaves the rest empty", () => {
    render(<StageSteps stage="decide" copy={copy} />);
    const steps = within(screen.getByRole("list", { name: copy.job.stages.label })).getAllByRole(
      "listitem",
    );
    expect(steps.map((step) => step.className)).toEqual(["done", "done", "now", ""]);
    expect(steps[0]!.querySelector("svg")).not.toBeNull();
    expect(steps[2]!.querySelector("svg")).toBeNull();
    expect(steps[2]).toHaveAttribute("aria-current", "step");
  });

  it("marks the current step as stepped back in words, not only in colour", () => {
    render(<StageSteps stage="basket" copy={copy} back />);
    expect(screen.getByText(new RegExp(copy.job.stepBack))).toBeInTheDocument();
  });

  it("shows when the request was sent instead of the next step", () => {
    render(<StageSteps stage="waiting" copy={copy} sentAt="10:42" />);
    const time = screen.getByText(copy.job.stepSent("10:42"));
    expect(time).toHaveClass("is-time");
    expect(screen.queryByText(copy.job.stepNext(copy.job.stages.readback))).toBeNull();
  });
});
