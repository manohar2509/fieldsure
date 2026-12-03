import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import { fakes, renderWith } from "../test/fakes";
import { Ops } from "./Ops";

describe("Ops screen", () => {
  it("lists events with name, correlation id and version, newest first", async () => {
    const fake = fakes();
    renderWith(fake, <Ops />);
    expect(await screen.findByText("No events yet.")).toBeInTheDocument();

    fake.emit({
      event: "draft.patched",
      work_order_id: "WO-4412",
      correlation_id: "c-1",
      version: 2,
    });
    fake.emit({
      event: "commit.done",
      work_order_id: "WO-4412",
      correlation_id: "c-2",
      version: 3,
    });

    const table = await screen.findByRole("table");
    const rows = within(table).getAllByRole("row").slice(1);
    expect(rows).toHaveLength(2);
    expect(rows[0]).toHaveTextContent("commit.done");
    expect(rows[0]).toHaveTextContent("c-2");
    expect(rows[0]).toHaveTextContent("3");
    expect(rows[1]).toHaveTextContent("draft.patched");
  });

  it("shows the stream status", async () => {
    renderWith(fakes(), <Ops />);
    expect(await screen.findByText(/Event stream: connected/)).toBeInTheDocument();
  });

  it("shows the job context and draft for the selected job", async () => {
    renderWith(fakes(), <Ops />);
    await userEvent.click(await screen.findByRole("button", { name: /WO-4412/ }));
    expect(await screen.findByText("₹5,000.00")).toBeInTheDocument();
    expect(screen.getByText("₹25,000.00")).toBeInTheDocument();
    expect(await screen.findAllByText("RF-410A")).toHaveLength(2);
    expect(screen.getByRole("table", { name: "Stock" })).toBeInTheDocument();
  });

  it("runs stress checks and loads the service report", async () => {
    const fake = fakes();
    renderWith(fake, <Ops />);
    await userEvent.click(await screen.findByRole("button", { name: "Stale approval" }));
    expect(await screen.findByText(/Stress stale_approval: blocked/)).toBeInTheDocument();

    await userEvent.click(await screen.findByRole("button", { name: /WO-4412/ }));
    await userEvent.click(await screen.findByRole("button", { name: "Load service report" }));
    expect(await screen.findByText(/Service report for WO-4412\./)).toBeInTheDocument();
  });
});
