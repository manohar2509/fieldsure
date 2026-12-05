import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { ApiError } from "../core/api";
import { draft, fakes, opsDashboard, renderWith } from "../test/fakes";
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

  it("shows the last, median and slowest-tenth reply times, and nothing before a sample", async () => {
    const fake = fakes();
    renderWith(fake, <Ops />);
    expect(await screen.findByText("No replies measured yet.")).toBeInTheDocument();
    for (const ms of [1200, 1800, 2400, 1500, 6000]) {
      fake.emit({ event: "latency.sample", work_order_id: "WO-4412", correlation_id: "c", ms });
    }
    const card = (await screen.findByRole("heading", { name: "Reply time" })).closest("section")!;
    expect(within(card).getByText("Last").nextSibling).toHaveTextContent("6.0 s");
    expect(within(card).getByText("Median").nextSibling).toHaveTextContent("1.8 s");
    expect(within(card).getByText("Slowest 1 in 10").nextSibling).toHaveTextContent("6.0 s");
    expect(within(card).getByText("Replies").nextSibling).toHaveTextContent("5");
  });

  it("ignores a latency sample without a number", async () => {
    const fake = fakes();
    renderWith(fake, <Ops />);
    await screen.findByText("No replies measured yet.");
    fake.emit({ event: "latency.sample", work_order_id: "WO-4412", correlation_id: "c" });
    expect(screen.getByText("No replies measured yet.")).toBeInTheDocument();
  });

  it("shows the action timeline for the chosen job and keeps agent actions out of the event list", async () => {
    const fake = fakes();
    fake.api.getJobActions!.mockResolvedValue([
      {
        seq: 1,
        at: "2026-12-05T10:00:00Z",
        kind: "heard",
        outcome: "info",
        summary: 'Heard: "do sensor"',
        code: null,
        reason: null,
        version: null,
      },
    ]);
    renderWith(fake, <Ops />);
    await userEvent.click(await screen.findByRole("button", { name: /WO-4412/ }));
    expect(await screen.findByText('Heard: "do sensor"')).toBeInTheDocument();
    fake.emit({ event: "agent.action", work_order_id: "WO-4412", correlation_id: "c", seq: 2 });
    expect(await screen.findByText("Nothing has happened yet.")).toBeInTheDocument();
  });

  it("filters events by work order and by words", async () => {
    const fake = fakes();
    renderWith(fake, <Ops />);
    await screen.findByText("Nothing has happened yet.");
    fake.emit({
      event: "draft.patched",
      work_order_id: "WO-4412",
      correlation_id: "c-1",
      version: 2,
    });
    fake.emit({
      event: "commit.done",
      work_order_id: "WO-4420",
      correlation_id: "c-2",
      version: 3,
    });
    await screen.findByRole("table");
    expect(screen.getByText("2 of 2")).toBeInTheDocument();

    await userEvent.selectOptions(screen.getByLabelText("Work order"), "WO-4420");
    expect(screen.getByText("1 of 2")).toBeInTheDocument();
    expect(screen.getByText(/Saved to the database/)).toBeInTheDocument();
    expect(screen.queryByText(/The order was changed/)).not.toBeInTheDocument();

    await userEvent.selectOptions(screen.getByLabelText("Work order"), "");
    await userEvent.type(screen.getByLabelText("Search events"), "changed");
    expect(screen.getByText("1 of 2")).toBeInTheDocument();
    expect(screen.queryByText(/Saved to the database/)).not.toBeInTheDocument();

    await userEvent.type(screen.getByLabelText("Search events"), "zzz");
    expect(screen.getByText("No events match this filter.")).toBeInTheDocument();
  });

  it("shows events as stacked cards, not a table, on a phone", async () => {
    vi.stubGlobal(
      "matchMedia",
      vi.fn(() => ({ matches: true, addEventListener: vi.fn(), removeEventListener: vi.fn() })),
    );
    const fake = fakes();
    renderWith(fake, <Ops />);
    await screen.findByText("Nothing has happened yet.");
    fake.emit({
      event: "commit.done",
      work_order_id: "WO-4412",
      correlation_id: "c-2",
      version: 3,
    });
    const list = await screen.findByRole("list", { name: "Events" });
    expect(within(list).getByText("Saved to the database (version 3)")).toBeInTheDocument();
    expect(within(list).getByText("WO-4412")).toBeInTheDocument();
    expect(within(list).queryByText("c-2")).not.toBeInTheDocument();
    expect(screen.queryByRole("table")).not.toBeInTheDocument();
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
    await userEvent.click(await screen.findByText("Demo & safety checks"));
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
    await userEvent.click(await screen.findByText("Demo & safety checks"));
    expect(
      await screen.findByText(/Uses a manager's approval after the order was changed/),
    ).toBeInTheDocument();
    expect(screen.getByText(/Two orders ask for the last unit/)).toBeInTheDocument();
  });

  it("asks before resetting the demo and does nothing if kept", async () => {
    const fake = fakes();
    const reset = vi.spyOn(fake.api, "resetDemo");
    renderWith(fake, <Ops />);
    await userEvent.click(await screen.findByText("Demo & safety checks"));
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

  it.each([
    ["accepted", "Email accepted by the mail server"],
    ["failed", "Email could not be sent"],
    ["disabled", "Email is not configured"],
    ["unknown", "Email delivery status is unknown"],
  ] as const)("preserves the account and shows %s email outcome", async (status, message) => {
    const fake = fakes();
    const existing = (await fake.services.api.listUsers!()).users[0]!;
    vi.mocked(fake.api.inviteUser!).mockResolvedValue({
      ...existing,
      id: "U-NEW",
      name: "Sita",
      invite_email_status: status,
    });
    fake.api.resendInvite = vi.fn().mockResolvedValue({
      user_id: "U-NEW",
      invite_email_sent: true,
      invite_email_status: "accepted",
    });
    renderWith(fake, <Ops />);
    await userEvent.click(screen.getByRole("tab", { name: "Team" }));
    await userEvent.type(await screen.findByLabelText("Full name"), "Sita");
    await userEvent.type(screen.getByLabelText("Google email"), "sita@coolserv.demo");
    await userEvent.click(screen.getByRole("button", { name: "Send invite" }));
    expect(await screen.findByText(new RegExp(message))).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Account created" })).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Resend email" }));
    expect(fake.api.resendInvite).toHaveBeenCalledWith("U-NEW");
    expect(fake.api.inviteUser).toHaveBeenCalledTimes(1);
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

  it("recovers a committed account after the invitation HTTP reply is lost", async () => {
    const fake = fakes();
    const base = await fake.services.api.listUsers!();
    vi.mocked(fake.api.inviteUser!).mockImplementation(async () => {
      vi.mocked(fake.api.listUsers!).mockResolvedValue({
        ...base,
        users: [
          ...base.users,
          {
            ...base.users[0]!,
            id: "SITA",
            name: "Sita",
            status: "invited",
            email: "sita@coolserv.demo",
          },
        ],
      });
      throw new TypeError("Network response lost");
    });
    renderWith(fake, <Ops />);
    await userEvent.click(screen.getByRole("tab", { name: "Team" }));
    await userEvent.type(await screen.findByLabelText("Full name"), "Sita");
    await userEvent.type(screen.getByLabelText("Google email"), "sita@coolserv.demo");
    await userEvent.click(screen.getByRole("button", { name: "Send invite" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Check People");
    expect(await screen.findByText("sita@coolserv.demo")).toBeInTheDocument();
    expect(fake.api.inviteUser).toHaveBeenCalledTimes(1);
  });

  it("assigns an open job from the Dispatch tab", async () => {
    const fake = fakes();
    fake.api.listAdminWorkOrders = vi.fn().mockResolvedValue({
      work_orders: [
        {
          work_order_id: "WO-4412",
          client_id: "CL-01",
          client_name: "Aurora Mall",
          serial_no: "VRF-02",
          equipment_model: "VRF outdoor unit",
          assigned_to: null,
          assigned_to_name: null,
          status: "open",
          tech_cap_paise: 300000,
          version: 1,
          priority: "normal",
          notes: null,
          created_by: "O-01",
          created_at: "2026-12-04T00:00:00Z",
        },
      ],
      clients: [],
      equipment: [],
    });
    renderWith(fake, <Ops />);
    await userEvent.click(screen.getByRole("tab", { name: "Dispatch" }));
    await userEvent.click(await screen.findByRole("button", { name: "Assign" }));
    await userEvent.selectOptions(screen.getByLabelText("Assign technician"), "U-RAVI");
    await userEvent.click(screen.getByRole("button", { name: "Save assignment" }));
    expect(fake.api.assignWorkOrder).toHaveBeenCalledWith("WO-4412", {
      technician_id: "U-RAVI",
      expected_version: 1,
      supersede_draft: false,
    });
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

describe("Ops dashboard", () => {
  it("shows the figures from the dashboard on the Live tab", async () => {
    const fake = fakes();
    fake.api.getDashboard!.mockResolvedValue(opsDashboard());
    renderWith(fake, <Ops />);
    expect(await screen.findByRole("region", { name: "Waiting on a manager" })).toHaveTextContent(
      "4",
    );
    expect(screen.getByRole("region", { name: "Jobs by state" })).toBeInTheDocument();
    expect(screen.getByRole("region", { name: "Voice health" })).toBeInTheDocument();
    expect(screen.getByText("Simulated 503 from the office system")).toBeInTheDocument();
  });

  it("keeps the safety checks and the demo reset inside their fold", async () => {
    const fake = fakes();
    fake.api.getDashboard!.mockResolvedValue(opsDashboard());
    renderWith(fake, <Ops />);
    await screen.findByRole("region", { name: "Voice health" });
    const fold = screen.getByText("Demo & safety checks").closest("details")!;
    expect(fold).not.toHaveAttribute("open");
    expect(within(fold).getByRole("button", { name: "Reset demo data" })).toBeInTheDocument();
  });

  it("does not show a manager's note, the approval or an Approve control, even for a draft waiting on a manager", async () => {
    const fake = fakes({
      draft: draft({
        phase: "AWAITING_APPROVAL",
        approvals: [
          {
            version: 2,
            canonical_hash: "0123456789abcdef0123",
            decision: "rejected",
            superseded: false,
            manager_id: "M-03",
            decided_at: "2026-12-05T09:00:00Z",
          },
        ],
      }),
    });
    fake.api.getDashboard!.mockResolvedValue(opsDashboard());
    renderWith(fake, <Ops />);
    await userEvent.click(await screen.findByRole("button", { name: /WO-4412/ }));
    await screen.findAllByText(/Manager review pending/);
    expect(screen.queryByText(/Private note/)).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /approve|reject/i })).not.toBeInTheDocument();
    expect(fake.api.listApprovals).not.toHaveBeenCalled();
    expect(fake.api.decideApproval).not.toHaveBeenCalled();
  });

  it("says 'Not available' with a retry when the dashboard fails, and the rest still works", async () => {
    const fake = fakes();
    fake.api.getDashboard!.mockRejectedValue(new ApiError(403, "FORBIDDEN", "No"));
    renderWith(fake, <Ops />);
    expect(await screen.findByText(/These figures could not be loaded/)).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "What is happening" })).toBeInTheDocument();
    fake.api.getDashboard!.mockResolvedValue(opsDashboard());
    await userEvent.click(screen.getByRole("button", { name: "Try again" }));
    expect(await screen.findByRole("region", { name: "Voice health" })).toBeInTheDocument();
  });

  it("loads the figures again when the stream resyncs", async () => {
    const fake = fakes();
    fake.api.getDashboard!.mockResolvedValue(opsDashboard());
    renderWith(fake, <Ops />);
    await screen.findByRole("region", { name: "Voice health" });
    const before = fake.api.getDashboard!.mock.calls.length;
    fake.resync();
    await waitFor(() => expect(fake.api.getDashboard!.mock.calls.length).toBeGreaterThan(before));
  });
});

describe("Ops Dispatch and Team loading", () => {
  const never = () => new Promise<never>(() => {});

  it("does not say the pool is empty before the dispatch queue has answered", async () => {
    const fake = fakes();
    fake.api.listAdminWorkOrders = vi.fn().mockReturnValue(never());
    renderWith(fake, <Ops />);
    await userEvent.click(screen.getByRole("tab", { name: "Dispatch" }));
    expect(
      screen.queryByText("No unclaimed work orders in the open pool."),
    ).not.toBeInTheDocument();
  });

  it("offers a retry when the dispatch queue fails to load, then shows the queue", async () => {
    const fake = fakes();
    fake.api.listAdminWorkOrders = vi
      .fn()
      .mockRejectedValueOnce(new Error("down"))
      .mockResolvedValue({ work_orders: [], clients: [], equipment: [] });
    renderWith(fake, <Ops />);
    await userEvent.click(screen.getByRole("tab", { name: "Dispatch" }));
    expect(await screen.findByText(/dispatch queue could not be loaded/i)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Try again" }));
    expect(
      await screen.findByText("No unclaimed work orders in the open pool."),
    ).toBeInTheDocument();
  });

  it("offers a retry when the team fails to load, never an empty list", async () => {
    const fake = fakes();
    fake.api.listUsers!.mockRejectedValueOnce(new Error("down"));
    renderWith(fake, <Ops />);
    await userEvent.click(screen.getByRole("tab", { name: "Team" }));
    expect(await screen.findByText(/team could not be loaded/i)).toBeInTheDocument();
    expect(screen.queryByText("No people in this view")).not.toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Try again" }));
    expect(await screen.findByText("Ravi")).toBeInTheDocument();
  });
});

describe("Ops job and draft card", () => {
  it("asks for a pick, and makes no draft or context request, until a job is chosen", async () => {
    const fake = fakes();
    renderWith(fake, <Ops />);
    expect(await screen.findByText("Pick a job in the list to see its draft.")).toBeInTheDocument();
    expect(fake.api.getDraft).not.toHaveBeenCalled();
    expect(fake.api.getJob).not.toHaveBeenCalled();
    await userEvent.click(screen.getByRole("button", { name: /WO-4412/ }));
    await waitFor(() => expect(fake.api.getDraft).toHaveBeenCalled());
    expect(screen.queryByText("Pick a job in the list to see its draft.")).not.toBeInTheDocument();
  });

  it("says plainly, with a retry, when the job list fails to load", async () => {
    const fake = fakes();
    fake.api.listJobs.mockRejectedValueOnce(new ApiError(500, null, "Internal Server Error"));
    renderWith(fake, <Ops />);
    expect(await screen.findByText(/job list could not be loaded/i)).toBeInTheDocument();
    expect(screen.queryByText("Internal Server Error")).not.toBeInTheDocument();
    const card = screen.getByRole("heading", { name: "Job and draft" }).closest("section")!;
    await userEvent.click(within(card).getByRole("button", { name: "Try again" }));
    expect(await screen.findByRole("button", { name: /WO-4412/ })).toBeInTheDocument();
  });
});
