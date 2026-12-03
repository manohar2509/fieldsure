import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import { fakes, job, renderWith } from "../test/fakes";
import { Manager } from "./Manager";

describe("Manager screen", () => {
  it("lists jobs with their phase and draft version", async () => {
    renderWith(fakes(), <Manager />);
    const item = await screen.findByRole("button", { name: /WO-4412/ });
    expect(item).toHaveTextContent("Aurora Mall");
    expect(item).toHaveTextContent("Drafting · v2");
  });

  it("shows the draft of the selected job and offers no approval yet", async () => {
    renderWith(fakes(), <Manager />);
    await userEvent.click(await screen.findByRole("button", { name: /WO-4412/ }));
    expect(await screen.findByText("RF-410A")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /approve/i })).not.toBeInTheDocument();
    expect(screen.getByText(/Approving a draft is not available yet/)).toBeInTheDocument();
  });

  it("says when a job has no draft", async () => {
    renderWith(
      fakes({ jobs: [job({ draft_id: null, draft_version: null, phase: "IDLE" })] }),
      <Manager />,
    );
    await userEvent.click(await screen.findByRole("button", { name: /WO-4412/ }));
    expect(screen.getByText("WO-4412 has no draft.")).toBeInTheDocument();
  });
});
