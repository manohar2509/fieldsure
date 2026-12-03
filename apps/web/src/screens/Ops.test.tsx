import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { fakes, renderWith } from "../test/fakes";
import { Ops } from "./Ops";

describe("Ops screen", () => {
  it("lists events in plain words with the raw name on hover, newest first", async () => {
    const fake = fakes();
    renderWith(fake, <Ops />);
    expect(await screen.findByText("Nothing has happened yet.")).toBeInTheDocument();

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
    expect(rows[0]).toHaveTextContent("Saved to the database (version 3)");
    expect(rows[0]).toHaveTextContent("c-2");
    expect(within(rows[0]!).getByRole("rowheader")).toHaveAttribute("title", "commit.done");
    expect(rows[1]).toHaveTextContent("The order was changed (version 2)");
    expect(rows[1]).not.toHaveTextContent("draft.patched");
  });

  it("shows the stream status", async () => {
    renderWith(fakes(), <Ops />);
    expect(await screen.findByText(/Live updates: connected/)).toBeInTheDocument();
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
    await userEvent.click(
      await screen.findByRole("button", { name: "Old approval after a change" }),
    );
    expect(
      await screen.findByText(/Passed: "Old approval after a change" was stopped/),
    ).toBeInTheDocument();

    await userEvent.click(await screen.findByRole("button", { name: /WO-4412/ }));
    await userEvent.click(await screen.findByRole("button", { name: "Load service report" }));
    expect(await screen.findByText(/Service report for WO-4412\./)).toBeInTheDocument();
  });

  it("says what each safety check tries", async () => {
    renderWith(fakes(), <Ops />);
    expect(
      await screen.findByText(/Uses a manager's approval after the order was changed/),
    ).toBeInTheDocument();
    expect(screen.getByText(/Two orders ask for the last unit/)).toBeInTheDocument();
  });

  it("asks before resetting the demo and does nothing if kept", async () => {
    const fake = fakes();
    const reset = vi.spyOn(fake.api, "resetDemo");
    renderWith(fake, <Ops />);
    await userEvent.click(await screen.findByRole("button", { name: "Reset demo data" }));
    const dialog = screen.getByRole("dialog", { name: "Reset demo data?" });
    expect(reset).not.toHaveBeenCalled();
    await userEvent.click(within(dialog).getByRole("button", { name: "Keep data" }));
    expect(reset).not.toHaveBeenCalled();
    await userEvent.click(screen.getByRole("button", { name: "Reset demo data" }));
    await userEvent.click(screen.getByRole("button", { name: "Yes, reset everything" }));
    expect(reset).toHaveBeenCalledTimes(1);
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  });

  it("puts invites and assigning on a Team tab", async () => {
    renderWith(fakes(), <Ops />);
    expect(screen.getByRole("tab", { name: "Live", selected: true })).toBeInTheDocument();
    expect(screen.queryByRole("heading", { name: "Team" })).not.toBeInTheDocument();
    await userEvent.click(screen.getByRole("tab", { name: "Team" }));
    expect(await screen.findByRole("heading", { name: "Team" })).toBeInTheDocument();
    expect(screen.getByLabelText("Full name")).toBeInTheDocument();
    expect(screen.getByLabelText("Google email")).toBeInTheDocument();
  });

  it("shows an invite outcome with a link to copy", async () => {
    const fake = fakes();
    renderWith(fake, <Ops />);
    await userEvent.click(screen.getByRole("tab", { name: "Team" }));
    await userEvent.type(await screen.findByLabelText("Full name"), "Sita");
    await userEvent.type(screen.getByLabelText("Google email"), "sita@coolserv.demo");
    await userEvent.click(screen.getByRole("button", { name: "Send invite" }));
    expect(fake.api.inviteUser).toHaveBeenCalledWith(
      expect.objectContaining({ name: "Sita", email: "sita@coolserv.demo", role: "technician" }),
    );
    const outcome = await screen.findByText(/can now sign in as Technician/);
    expect(outcome).toHaveTextContent("sita@coolserv.demo");
    expect(screen.getByText(/\/login\?email=sita%40coolserv.demo/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Copy link" })).toBeInTheDocument();
  });

  it("shows a plain error when an invite fails", async () => {
    const fake = fakes();
    vi.mocked(fake.api.inviteUser!).mockRejectedValueOnce(
      new Error("That email is already invited"),
    );
    renderWith(fake, <Ops />);
    await userEvent.click(screen.getByRole("tab", { name: "Team" }));
    await userEvent.type(await screen.findByLabelText("Full name"), "Sita");
    await userEvent.type(screen.getByLabelText("Google email"), "sita@coolserv.demo");
    await userEvent.click(screen.getByRole("button", { name: "Send invite" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("That email is already invited");
    expect(screen.queryByText("Invite saved")).not.toBeInTheDocument();
  });

  it("assigns an open job from its own row", async () => {
    const fake = fakes();
    renderWith(fake, <Ops />);
    await userEvent.click(screen.getByRole("tab", { name: "Team" }));
    const assign = await screen.findByRole("button", { name: "Assign WO-4412" });
    expect(assign).toBeDisabled();
    await userEvent.selectOptions(screen.getByLabelText("Technician for WO-4412"), "U-RAVI");
    await userEvent.click(assign);
    expect(fake.api.assignWorkOrder).toHaveBeenCalledWith("WO-4412", "U-RAVI");
    expect(await screen.findByText("WO-4412 is now with Ravi.")).toBeInTheDocument();
  });

  it("asks before disabling someone", async () => {
    const fake = fakes();
    renderWith(fake, <Ops />);
    await userEvent.click(screen.getByRole("tab", { name: "Team" }));
    await userEvent.click(await screen.findByRole("button", { name: "Disable" }));
    const dialog = screen.getByRole("dialog", { name: "Disable Ravi?" });
    expect(fake.api.updateUser).not.toHaveBeenCalled();
    await userEvent.click(within(dialog).getByRole("button", { name: "Keep active" }));
    expect(fake.api.updateUser).not.toHaveBeenCalled();
    await userEvent.click(screen.getByRole("button", { name: "Disable" }));
    await userEvent.click(screen.getByRole("button", { name: "Yes, disable" }));
    expect(fake.api.updateUser).toHaveBeenCalledWith("U-RAVI", { status: "disabled" });
  });
});
