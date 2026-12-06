import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Route, Routes } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import { ApiError } from "../core/api";
import { dispatchOrder, draft, fakes, opsDashboard, renderWith, type Fakes } from "../test/fakes";
import { Ops } from "./Ops";

afterEach(() => vi.unstubAllGlobals());

function show(fake: Fakes, path = "/ops") {
  return renderWith(
    fake,
    <Routes>
      <Route path="/ops/*" element={<Ops />} />
    </Routes>,
    path,
  );
}

function phone() {
  vi.stubGlobal("matchMedia", (query: string) => ({
    matches: query.includes("max-width"),
    addEventListener: () => undefined,
    removeEventListener: () => undefined,
  }));
}

const recent = (over = {}) => ({
  event: "approval.decided",
  work_order_id: "WO-4510",
  correlation_id: "d-1",
  version: 1,
  decision: "rejected",
  at: "2026-12-04T09:12:00Z",
  ...over,
});

describe("Ops shell", () => {
  it.each([
    ["/ops", "Overview"],
    ["/ops/jobs", "Jobs"],
    ["/ops/people", "People"],
    ["/ops/insights", "Insights"],
    ["/ops/activity", "Activity"],
  ])("names the page %s with one heading, and shows the stream status", async (path, title) => {
    show(fakes(), path);
    expect(await screen.findByRole("heading", { level: 1, name: title })).toBeInTheDocument();
    expect(await screen.findByText(/Live updates: connected/)).toBeInTheDocument();
  });

  it("has five tabs at the bottom of a phone, in the same order as the header", async () => {
    show(fakes());
    const bar = await screen.findByRole("navigation", { name: "Ops screens" });
    expect(
      within(bar)
        .getAllByRole("link")
        .map((a) => a.getAttribute("href")),
    ).toEqual(["/ops", "/ops/jobs", "/ops/people", "/ops/insights", "/ops/activity"]);
  });

  it("sends an unknown page back to Overview", async () => {
    show(fakes(), "/ops/nowhere");
    expect(await screen.findByRole("heading", { level: 1, name: "Overview" })).toBeInTheDocument();
  });
});

describe("Ops Overview", () => {
  it("shows the figures from the dashboard", async () => {
    const fake = fakes();
    fake.api.getDashboard!.mockResolvedValue(opsDashboard());
    show(fake);
    expect(await screen.findByRole("region", { name: "Waiting on a manager" })).toHaveTextContent(
      "4",
    );
    expect(screen.getByRole("region", { name: "Needs attention" })).toBeInTheDocument();
    expect(screen.getByRole("region", { name: "Jobs by stage" })).toBeInTheDocument();
  });

  it("says 'Not available' with a retry when the dashboard fails", async () => {
    const fake = fakes();
    fake.api.getDashboard!.mockRejectedValue(new ApiError(403, "FORBIDDEN", "No"));
    show(fake);
    expect(await screen.findByText(/These figures could not be loaded/)).toBeInTheDocument();
    fake.api.getDashboard!.mockResolvedValue(opsDashboard());
    await userEvent.click(screen.getByRole("button", { name: "Try again" }));
    expect(await screen.findByRole("region", { name: "Jobs by stage" })).toBeInTheDocument();
  });

  it("loads the figures again when the stream resyncs", async () => {
    const fake = fakes();
    fake.api.getDashboard!.mockResolvedValue(opsDashboard());
    show(fake);
    await screen.findByRole("region", { name: "Jobs by stage" });
    const before = fake.api.getDashboard!.mock.calls.length;
    fake.resync();
    await waitFor(() => expect(fake.api.getDashboard!.mock.calls.length).toBeGreaterThan(before));
  });
});

describe("Ops Activity", () => {
  it("lists the earlier decisions on load, with the day, and puts live events above them", async () => {
    const fake = fakes();
    fake.api.listRecentEvents!.mockResolvedValue([
      recent(),
      recent({ event: "approval.requested", decision: null, correlation_id: "d-0" }),
    ]);
    show(fake, "/ops/activity");
    const table = await screen.findByRole("table", { name: "Events" });
    let rows = within(table).getAllByRole("row").slice(1);
    expect(rows).toHaveLength(2);
    expect(rows[0]).toHaveTextContent("The manager said no");
    expect(rows[0]).toHaveTextContent(/4 Dec, \d\d:\d\d/);
    expect(rows[0]).toHaveTextContent("WO-4510");
    fake.emit({
      event: "commit.done",
      work_order_id: "WO-4412",
      correlation_id: "c-2",
      version: 3,
    });
    rows = within(await screen.findByRole("table", { name: "Events" }))
      .getAllByRole("row")
      .slice(1);
    expect(rows).toHaveLength(3);
    expect(rows[0]).toHaveTextContent("Saved to the database (version 3)");
    expect(within(rows[0]!).getByRole("rowheader")).toHaveAttribute("title", "commit.done");
    expect(rows[1]).toHaveTextContent("The manager said no");
  });

  it("never shows a manager's note, only the decision in words", async () => {
    const fake = fakes();
    fake.api.listRecentEvents!.mockResolvedValue([recent()]);
    show(fake, "/ops/activity");
    await screen.findByRole("table", { name: "Events" });
    expect(screen.queryByText(/note|reason/i)).not.toBeInTheDocument();
  });

  it("says plainly when nothing has happened, and when the earlier decisions could not be loaded", async () => {
    const fake = fakes();
    fake.api.listRecentEvents!.mockRejectedValue(new ApiError(500, null, "boom"));
    show(fake, "/ops/activity");
    expect(await screen.findByText("Nothing has happened yet.")).toBeInTheDocument();
    expect(await screen.findByText(/earlier decisions could not be loaded/)).toBeInTheDocument();
  });

  it("shows the first 25 and loads 25 more on request", async () => {
    const fake = fakes();
    fake.api.listRecentEvents!.mockResolvedValue(
      Array.from({ length: 60 }, (_, i) => recent({ correlation_id: `d-${i}` })),
    );
    show(fake, "/ops/activity");
    const table = await screen.findByRole("table", { name: "Events" });
    expect(within(table).getAllByRole("row")).toHaveLength(26);
    await userEvent.click(screen.getByRole("button", { name: "Show 25 more" }));
    expect(within(screen.getByRole("table", { name: "Events" })).getAllByRole("row")).toHaveLength(
      51,
    );
  });

  it("filters events by work order and by words, and keeps agent actions out", async () => {
    const fake = fakes();
    show(fake, "/ops/activity");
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
    fake.emit({ event: "agent.action", work_order_id: "WO-4412", correlation_id: "c", seq: 2 });
    await screen.findByRole("table");
    expect(screen.getByText("2 of 2")).toBeInTheDocument();
    await userEvent.selectOptions(screen.getByLabelText("Work order"), "WO-4420");
    expect(screen.getByText("1 of 2")).toBeInTheDocument();
    expect(screen.queryByText(/The order was changed/)).not.toBeInTheDocument();
    await userEvent.selectOptions(screen.getByLabelText("Work order"), "");
    await userEvent.type(screen.getByLabelText("Search events"), "zzz");
    expect(screen.getByText("No events match this filter.")).toBeInTheDocument();
  });

  it("shows events as stacked cards on a phone", async () => {
    phone();
    const fake = fakes();
    fake.api.listRecentEvents!.mockResolvedValue([recent()]);
    show(fake, "/ops/activity");
    const list = await screen.findByRole("list", { name: "Events" });
    expect(within(list).getByText(/The manager said no/)).toBeInTheDocument();
    expect(within(list).queryByText("d-1")).not.toBeInTheDocument();
  });

  it("shows the last, median and slowest-tenth reply times, and nothing before a sample", async () => {
    const fake = fakes();
    show(fake, "/ops/activity");
    expect(await screen.findByText("No replies measured yet.")).toBeInTheDocument();
    for (const ms of [1200, 1800, 2400, 1500, 6000]) {
      fake.emit({ event: "latency.sample", work_order_id: "WO-4412", correlation_id: "c", ms });
    }
    const card = (await screen.findByRole("heading", { name: "Reply time" })).closest("section")!;
    expect(within(card).getByText("Last").nextSibling).toHaveTextContent("6.0 s");
    expect(within(card).getByText("Median").nextSibling).toHaveTextContent("1.8 s");
    expect(within(card).getByText("Replies").nextSibling).toHaveTextContent("5");
  });

  it("ignores a latency sample without a number", async () => {
    const fake = fakes();
    show(fake, "/ops/activity");
    await screen.findByText("No replies measured yet.");
    fake.emit({ event: "latency.sample", work_order_id: "WO-4412", correlation_id: "c" });
    expect(screen.getByText("No replies measured yet.")).toBeInTheDocument();
  });

  it("keeps the safety checks and the reset inside a fold, and says what each check tries", async () => {
    show(fakes(), "/ops/activity");
    const fold = (await screen.findByText("Demo and safety checks")).closest("details")!;
    expect(fold).not.toHaveAttribute("open");
    expect(within(fold).getByRole("button", { name: "Reset demo data" })).toBeInTheDocument();
    expect(within(fold).getByText(/Two orders ask for the last unit/)).toBeInTheDocument();
  });

  it("runs a safety check and says it passed", async () => {
    show(fakes(), "/ops/activity");
    await userEvent.click(await screen.findByText("Demo and safety checks"));
    await userEvent.click(screen.getByRole("button", { name: "Old approval after a change" }));
    expect(
      await screen.findByText(/Passed: "Old approval after a change" was stopped/),
    ).toBeInTheDocument();
  });

  it("asks before resetting the demo, does nothing if kept, and reloads the events after a reset", async () => {
    const fake = fakes();
    show(fake, "/ops/activity");
    await userEvent.click(await screen.findByText("Demo and safety checks"));
    await userEvent.click(screen.getByRole("button", { name: "Reset demo data" }));
    const dialog = screen.getByRole("dialog", { name: "Reset demo data?" });
    expect(fake.api.resetDemo).not.toHaveBeenCalled();
    await userEvent.click(within(dialog).getByRole("button", { name: "Keep data" }));
    expect(fake.api.resetDemo).not.toHaveBeenCalled();
    const before = fake.api.listRecentEvents!.mock.calls.length;
    await userEvent.click(screen.getByRole("button", { name: "Reset demo data" }));
    await userEvent.click(screen.getByRole("button", { name: "Yes, reset everything" }));
    expect(fake.api.resetDemo).toHaveBeenCalledTimes(1);
    await waitFor(() =>
      expect(fake.api.listRecentEvents!.mock.calls.length).toBeGreaterThan(before),
    );
  });
});

describe("Ops Jobs", () => {
  const many = (n: number) =>
    Array.from({ length: n }, (_, i) =>
      dispatchOrder({ work_order_id: `WO-${5000 + i}`, serial_no: `U-${i}` }),
    );

  it("shows the open pool first, and the assigned jobs below with plain words", async () => {
    show(fakes(), "/ops/jobs");
    const pool = await screen.findByRole("region", { name: "Open pool (1)" });
    expect(within(pool).getByText("WO-4420")).toBeInTheDocument();
    expect(within(pool).getByRole("button", { name: "Assign" })).toBeInTheDocument();
    const table = screen.getByRole("table", { name: "Assigned jobs" });
    expect(within(table).getByText("WO-4412")).toBeInTheDocument();
    expect(within(table).getByText("Ravi")).toBeInTheDocument();
    expect(within(table).getByText("Open")).toBeInTheDocument();
    expect(within(table).queryByText("WO-4420")).toBeNull();
    expect(table).not.toHaveTextContent(/v1|U-RAVI|T-17/);
  });

  it("shows active jobs first and the finished ones only when asked", async () => {
    show(fakes(), "/ops/jobs");
    const table = await screen.findByRole("table", { name: "Assigned jobs" });
    expect(within(table).queryByText("WO-4301")).toBeNull();
    await userEvent.click(screen.getByRole("button", { name: "Completed or cancelled" }));
    expect(screen.getByRole("button", { name: "Completed or cancelled" })).toHaveAttribute(
      "aria-pressed",
      "true",
    );
    const closed = screen.getByRole("table", { name: "Assigned jobs" });
    expect(within(closed).getByText("WO-4301")).toBeInTheDocument();
    expect(within(closed).queryByText("WO-4412")).toBeNull();
    await userEvent.click(screen.getByRole("button", { name: "All" }));
    expect(
      within(screen.getByRole("table", { name: "Assigned jobs" })).getAllByRole("row"),
    ).toHaveLength(3);
  });

  it("filters by technician, client and words, and says when nothing matches", async () => {
    show(fakes(), "/ops/jobs");
    await screen.findByRole("table", { name: "Assigned jobs" });
    await userEvent.type(screen.getByLabelText("Search jobs"), "zzz");
    expect(screen.getByText("No jobs match these filters.")).toBeInTheDocument();
    await userEvent.clear(screen.getByLabelText("Search jobs"));
    await userEvent.type(screen.getByLabelText("Search jobs"), "vrf-02");
    expect(screen.getByRole("table", { name: "Assigned jobs" })).toBeInTheDocument();
    await userEvent.selectOptions(screen.getByLabelText("Client"), "CL-01");
    expect(screen.getByText("WO-4412")).toBeInTheDocument();
  });

  it("pages after 25 rows, and holds the page when a filter shortens the list", async () => {
    const fake = fakes();
    fake.api.listAdminWorkOrders!.mockResolvedValue({
      work_orders: many(30),
      clients: [],
      equipment: [],
    });
    show(fake, "/ops/jobs");
    const table = await screen.findByRole("table", { name: "Assigned jobs" });
    expect(within(table).getAllByRole("row")).toHaveLength(26);
    expect(screen.getByText("1 to 25 of 30")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Next" }));
    expect(screen.getByText("26 to 30 of 30")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Next" })).toBeDisabled();
    await userEvent.type(screen.getByLabelText("Search jobs"), "WO-5001");
    expect(screen.getByText("1 to 1 of 1")).toBeInTheDocument();
    expect(screen.queryByRole("navigation", { name: "Pages" })).toBeNull();
  });

  it("assigns a job from the pool", async () => {
    const fake = fakes();
    show(fake, "/ops/jobs");
    await userEvent.click(await screen.findByRole("button", { name: "Assign" }));
    await userEvent.selectOptions(screen.getByLabelText("Assign technician"), "U-RAVI");
    await userEvent.click(screen.getByRole("button", { name: "Save assignment" }));
    expect(fake.api.assignWorkOrder).toHaveBeenCalledWith("WO-4420", {
      technician_id: "U-RAVI",
      expected_version: 1,
      supersede_draft: false,
    });
    expect(await screen.findByText("Assigned WO-4420 to Ravi")).toBeInTheDocument();
  });

  it("offers Reassign on an open job and Locked on the rest", async () => {
    show(fakes(), "/ops/jobs");
    const table = await screen.findByRole("table", { name: "Assigned jobs" });
    expect(within(table).getByRole("button", { name: "Reassign" })).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "All" }));
    expect(
      within(screen.getByRole("table", { name: "Assigned jobs" })).getByText("Locked"),
    ).toBeInTheDocument();
  });

  it("shows a refusal when assigning fails", async () => {
    const fake = fakes();
    fake.api.assignWorkOrder!.mockRejectedValueOnce(new ApiError(409, "STALE_VERSION", "Changed"));
    show(fake, "/ops/jobs");
    await userEvent.click(await screen.findByRole("button", { name: "Assign" }));
    await userEvent.click(screen.getByRole("button", { name: "Save assignment" }));
    expect(await screen.findByText("Changed")).toBeInTheDocument();
  });

  it("posts a work order, naming people and not ids", async () => {
    const fake = fakes();
    show(fake, "/ops/jobs");
    await userEvent.click(await screen.findByRole("button", { name: "Post work order" }));
    const sheet = screen.getByRole("dialog", { name: "Post work order" });
    expect(within(sheet).getByRole("option", { name: "Ravi" })).toBeInTheDocument();
    expect(sheet).not.toHaveTextContent(/U-RAVI|CL-01/);
    await userEvent.selectOptions(within(sheet).getByLabelText("Dispatch priority"), "urgent");
    await userEvent.type(within(sheet).getByLabelText("Job symptom"), "Chiller trips on start");
    await userEvent.type(within(sheet).getByLabelText("Job site name"), "East Block");
    await userEvent.type(within(sheet).getByLabelText("Job contact phone"), "+91 555 010 0000");
    await userEvent.click(within(sheet).getByRole("button", { name: "Post work order" }));
    expect(fake.api.createWorkOrder).toHaveBeenCalledWith(
      expect.objectContaining({
        client_id: "CL-01",
        serial_no: "VRF-02",
        priority: "urgent",
        symptom: "Chiller trips on start",
        site_name: "East Block",
        site_address: null,
        contact_phone: "+91 555 010 0000",
        scheduled_from: null,
      }),
    );
    expect(await screen.findByText(/Posted WO-4500/)).toBeInTheDocument();
  });

  it("does not post a job with a symptom that is too short or a phone with letters", async () => {
    const fake = fakes();
    show(fake, "/ops/jobs");
    await userEvent.click(await screen.findByRole("button", { name: "Post work order" }));
    const sheet = screen.getByRole("dialog", { name: "Post work order" });
    await userEvent.type(within(sheet).getByLabelText("Job symptom"), "abc");
    await userEvent.click(within(sheet).getByRole("button", { name: "Post work order" }));
    expect(fake.api.createWorkOrder).not.toHaveBeenCalled();
    await userEvent.clear(within(sheet).getByLabelText("Job symptom"));
    await userEvent.type(within(sheet).getByLabelText("Job symptom"), "Chiller trips on start");
    await userEvent.type(within(sheet).getByLabelText("Job contact phone"), "call me");
    await userEvent.click(within(sheet).getByRole("button", { name: "Post work order" }));
    expect(fake.api.createWorkOrder).not.toHaveBeenCalled();
    expect(await screen.findByText(/digits, spaces, plus and dash/)).toBeInTheDocument();
  });

  it("edits the details of an open job with the version it was shown", async () => {
    const fake = fakes();
    show(fake, "/ops/jobs");
    await userEvent.click(await screen.findByRole("button", { name: /WO-4412/ }));
    const panel = await screen.findByRole("region", { name: "WO-4412 Aurora Mall" });
    expect(within(panel).getByText("Outdoor unit trips on high pressure")).toBeInTheDocument();
    await userEvent.click(within(panel).getByRole("button", { name: "Edit details" }));
    const sheet = screen.getByRole("dialog", { name: "Details of WO-4412" });
    const site = within(sheet).getByLabelText("Job site name");
    await userEvent.clear(site);
    await userEvent.type(site, "West Block");
    await userEvent.click(within(sheet).getByRole("button", { name: "Save details" }));
    expect(fake.api.editJobDetails).toHaveBeenCalledWith(
      "WO-4412",
      expect.objectContaining({ site_name: "West Block", expected_version: 1 }),
    );
    expect(await screen.findByText("Saved the details of WO-4412")).toBeInTheDocument();
  });

  it("offers no edit on a closed job", async () => {
    const fake = fakes();
    fake.api.listAdminWorkOrders!.mockResolvedValue({
      work_orders: [dispatchOrder({ status: "completed" })],
      clients: [],
      equipment: [],
    });
    show(fake, "/ops/jobs");
    await userEvent.click(await screen.findByRole("button", { name: "All" }));
    await userEvent.click(await screen.findByRole("button", { name: /WO-4412/ }));
    const panel = await screen.findByRole("region", { name: "WO-4412 Aurora Mall" });
    expect(within(panel).queryByRole("button", { name: "Edit details" })).toBeNull();
  });

  it("does not say the pool is empty before the list has answered", async () => {
    const fake = fakes();
    fake.api.listAdminWorkOrders!.mockReturnValue(new Promise(() => {}));
    show(fake, "/ops/jobs");
    await screen.findByRole("heading", { level: 1, name: "Jobs" });
    expect(screen.queryByText(/Open pool/)).toBeNull();
    expect(screen.queryByText("No jobs match these filters.")).toBeNull();
  });

  it("offers a retry when the jobs fail to load, then shows them", async () => {
    const fake = fakes();
    const ok = await fake.services.api.listAdminWorkOrders!();
    fake.api.listAdminWorkOrders!.mockRejectedValueOnce(new Error("down")).mockResolvedValue(ok);
    show(fake, "/ops/jobs");
    expect(await screen.findByText(/jobs could not be loaded/i)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Try again" }));
    expect(await screen.findByRole("table", { name: "Assigned jobs" })).toBeInTheDocument();
  });

  it("opens one job beside the list, with its context, draft and the agent's steps", async () => {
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
    show(fake, "/ops/jobs");
    await userEvent.click(await screen.findByRole("button", { name: /WO-4412/ }));
    const panel = await screen.findByRole("region", { name: "WO-4412 Aurora Mall" });
    expect(within(panel).getByText("Ravi")).toBeInTheDocument();
    expect(await within(panel).findByText("₹5,000.00")).toBeInTheDocument();
    expect(within(panel).getByRole("table", { name: "Stock" })).toBeInTheDocument();
    expect(await within(panel).findByText('Heard: "do sensor"')).toBeInTheDocument();
    expect(screen.getByRole("table", { name: "Assigned jobs" })).toBeInTheDocument();
    await userEvent.click(within(panel).getByRole("button", { name: "Close" }));
    expect(screen.queryByRole("region", { name: "WO-4412 Aurora Mall" })).toBeNull();
  });

  it("shows the job history in the job panel, and no manager actions", async () => {
    const fake = fakes();
    fake.api.getJobTimeline!.mockResolvedValue({
      work_order_id: "WO-4412",
      audience: "internal",
      entries: [
        {
          id: "a",
          at: "2026-12-06T09:00:00Z",
          kind: "rejected",
          summary: "Said no to the request",
          actor_role: "manager",
          actor_name: null,
          note: null,
          error: null,
          refs: [],
        },
      ],
      truncated: false,
    });
    show(fake, "/ops/jobs");
    await userEvent.click(await screen.findByRole("button", { name: /WO-4412/ }));
    const panel = await screen.findByRole("region", { name: "WO-4412 Aurora Mall" });
    expect(await within(panel).findByText("Said no")).toBeInTheDocument();
    expect(fake.api.getJobTimeline).toHaveBeenCalledWith("WO-4412", "internal");
    expect(within(panel).queryByRole("button", { name: /approve|reject/i })).toBeNull();
  });

  it("makes no request for a job until one is opened", async () => {
    const fake = fakes();
    show(fake, "/ops/jobs");
    await screen.findByRole("table", { name: "Assigned jobs" });
    expect(fake.api.getDraft).not.toHaveBeenCalled();
    expect(fake.api.getJob).not.toHaveBeenCalled();
  });

  it("loads the service report for the opened job", async () => {
    show(fakes(), "/ops/jobs");
    await userEvent.click(await screen.findByRole("button", { name: /WO-4412/ }));
    await userEvent.click(await screen.findByRole("button", { name: "Load service report" }));
    expect(await screen.findByText(/Service report for WO-4412\./)).toBeInTheDocument();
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
            note: "Private note",
          },
        ],
      }),
    });
    show(fake, "/ops/jobs");
    await userEvent.click(await screen.findByRole("button", { name: /WO-4412/ }));
    await screen.findAllByText(/Manager review pending/);
    expect(screen.queryByText(/Private note/)).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /approve|reject/i })).not.toBeInTheDocument();
    expect(fake.api.listApprovals).not.toHaveBeenCalled();
    expect(fake.api.decideApproval).not.toHaveBeenCalled();
  });

  it("on a phone, opens a job on its own screen with a way back", async () => {
    phone();
    show(fakes(), "/ops/jobs");
    await userEvent.click(await screen.findByRole("button", { name: /WO-4412/ }));
    const panel = await screen.findByRole("region", { name: "WO-4412 Aurora Mall" });
    expect(screen.queryByRole("heading", { name: "Assigned jobs" })).toBeNull();
    await userEvent.click(within(panel).getByRole("button", { name: "Back to the list" }));
    expect(await screen.findByRole("heading", { name: "Assigned jobs" })).toBeInTheDocument();
  });
});

describe("Ops People", () => {
  const people = async (fake: Fakes) => {
    const base = await fake.services.api.listUsers!();
    const ravi = base.users[0]!;
    const priya = {
      ...ravi,
      id: "M-03",
      name: "Priya",
      email: "priya@x.demo",
      role: "manager" as const,
      approval_limit_paise: 5000000,
      van_warehouse_id: null,
    };
    fake.api.listUsers!.mockResolvedValue({
      ...base,
      users: [
        priya,
        { ...ravi, manager_id: "M-03" },
        {
          ...ravi,
          id: "U-SITA",
          name: "Sita",
          email: "sita@x.demo",
          status: "invited" as const,
          manager_id: null,
        },
        {
          ...ravi,
          id: "U-VIK",
          name: "Vikram",
          email: "vik@x.demo",
          status: "disabled" as const,
          manager_id: "M-03",
        },
      ],
    });
  };

  it("lists people with their role, status, language, team and van, in words", async () => {
    const fake = fakes();
    await people(fake);
    show(fake, "/ops/people");
    const table = await screen.findByRole("table", { name: "People" });
    const ravi = within(table).getByText("Ravi").closest("tr")!;
    expect(ravi).toHaveTextContent("Technician");
    expect(ravi).toHaveTextContent("Active");
    expect(ravi).toHaveTextContent("Reports to Priya");
    expect(ravi).toHaveTextContent("Van 1");
    const priya = within(table).getByText("Priya").closest("tr")!;
    expect(priya).toHaveTextContent("Limit ₹50,000 · 2 technicians");
    expect(table).not.toHaveTextContent(/VAN-1|M-03/);
  });

  it("shows the team figures from the dashboard above the list", async () => {
    const fake = fakes();
    fake.api.getDashboard!.mockResolvedValue(opsDashboard());
    show(fake, "/ops/people");
    expect(await screen.findByText(/10 active, 1 invited, 1 disabled/)).toBeInTheDocument();
  });

  it("filters by role chip and by search", async () => {
    const fake = fakes();
    await people(fake);
    show(fake, "/ops/people");
    await screen.findByRole("table", { name: "People" });
    await userEvent.click(screen.getByRole("button", { name: "Managers" }));
    expect(screen.getByText("1 of 4")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Invited" }));
    expect(
      within(screen.getByRole("table", { name: "People" })).getByText("Sita"),
    ).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "All" }));
    await userEvent.type(screen.getByLabelText("Search people"), "vik@");
    expect(screen.getByText("1 of 4")).toBeInTheDocument();
    await userEvent.type(screen.getByLabelText("Search people"), "zz");
    expect(screen.getByText("No people in this view")).toBeInTheDocument();
  });

  it("has no invite form until Invite person is pressed, and opens one in a sheet", async () => {
    show(fakes(), "/ops/people");
    await screen.findByRole("table", { name: "People" });
    expect(screen.queryByLabelText("Full name")).toBeNull();
    await userEvent.click(screen.getByRole("button", { name: "Invite person" }));
    const sheet = screen.getByRole("dialog", { name: "Invite a person" });
    expect(within(sheet).getByLabelText("Full name")).toBeInTheDocument();
    expect(within(sheet).getByLabelText("Google email")).toBeInTheDocument();
  });

  const invite = async () => {
    await userEvent.click(await screen.findByRole("button", { name: "Invite person" }));
    await userEvent.type(screen.getByLabelText("Full name"), "Sita");
    await userEvent.type(screen.getByLabelText("Google email"), "sita@coolserv.demo");
    await userEvent.click(screen.getByRole("button", { name: "Send invite" }));
  };

  it("shows an invite outcome with a link to copy", async () => {
    const fake = fakes();
    show(fake, "/ops/people");
    await invite();
    expect(fake.api.inviteUser).toHaveBeenCalledWith(
      expect.objectContaining({ name: "Sita", email: "sita@coolserv.demo", role: "technician" }),
    );
    expect(await screen.findByText(/can now sign in as Technician/)).toHaveTextContent(
      "sita@coolserv.demo",
    );
    expect(screen.getByText(/\/login\?email=sita%40coolserv.demo/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Copy link" })).toBeInTheDocument();
  });

  it.each([
    ["accepted", "Email accepted by the mail server"],
    ["failed", "Email could not be sent"],
    ["disabled", "Email is not configured"],
    ["unknown", "Email delivery status is unknown"],
  ] as const)("keeps the account and shows the %s email outcome", async (status, message) => {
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
    show(fake, "/ops/people");
    await invite();
    expect(await screen.findByText(new RegExp(message))).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Account created" })).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Resend email" }));
    expect(fake.api.resendInvite).toHaveBeenCalledWith("U-NEW");
    expect(fake.api.inviteUser).toHaveBeenCalledTimes(1);
  });

  it("can invite another person from the result", async () => {
    show(fakes(), "/ops/people");
    await invite();
    await userEvent.click(await screen.findByRole("button", { name: "Invite another" }));
    expect(screen.getByLabelText("Full name")).toHaveValue("");
  });

  it("shows a plain error when an invite fails, and no success", async () => {
    const fake = fakes();
    vi.mocked(fake.api.inviteUser!).mockRejectedValueOnce(
      new Error("That email is already invited"),
    );
    show(fake, "/ops/people");
    await invite();
    expect(await screen.findByRole("alert")).toHaveTextContent("That email is already invited");
    expect(screen.queryByRole("heading", { name: "Account created" })).toBeNull();
  });

  it("recovers a committed account after the invitation reply is lost", async () => {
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
    show(fake, "/ops/people");
    await invite();
    expect(await screen.findByRole("alert")).toHaveTextContent("Check People");
    expect(fake.api.inviteUser).toHaveBeenCalledTimes(1);
    await userEvent.click(screen.getByRole("button", { name: "Close" }));
    expect(await screen.findByText("sita@coolserv.demo")).toBeInTheDocument();
  });

  it("asks before disabling someone, and reactivates without asking", async () => {
    const fake = fakes();
    show(fake, "/ops/people");
    await userEvent.click(await screen.findByRole("button", { name: "Disable" }));
    const dialog = screen.getByRole("dialog", { name: "Disable Ravi?" });
    expect(fake.api.updateUser).not.toHaveBeenCalled();
    await userEvent.click(within(dialog).getByRole("button", { name: "Keep active" }));
    expect(fake.api.updateUser).not.toHaveBeenCalled();
    await userEvent.click(screen.getByRole("button", { name: "Disable" }));
    await userEvent.click(screen.getByRole("button", { name: "Yes, disable" }));
    expect(fake.api.updateUser).toHaveBeenCalledWith("U-RAVI", { status: "disabled" });
  });

  it("reactivates a disabled person at once", async () => {
    const fake = fakes();
    await people(fake);
    show(fake, "/ops/people");
    await userEvent.click(await screen.findByRole("button", { name: "Reactivate" }));
    expect(fake.api.updateUser).toHaveBeenCalledWith("U-VIK", { status: "active" });
  });

  it("groups technicians under their manager, and changes a manager from the list", async () => {
    const fake = fakes();
    await people(fake);
    show(fake, "/ops/people");
    await screen.findByRole("table", { name: "People" });
    await userEvent.click(screen.getByRole("button", { name: "By manager" }));
    const group = screen.getByRole("region", { name: "Priya" });
    expect(group).toHaveTextContent("Limit ₹50,000");
    expect(group).toHaveTextContent("2 technicians");
    expect(group).not.toHaveTextContent("M-03");
    await userEvent.selectOptions(within(group).getAllByLabelText("Manager for Ravi")[0]!, "");
    expect(fake.api.updateUser).toHaveBeenCalledWith("U-RAVI", { manager_id: null });
  });

  it("offers a retry when people fail to load, never an empty list", async () => {
    const fake = fakes();
    fake.api.listUsers!.mockRejectedValueOnce(new Error("down"));
    show(fake, "/ops/people");
    expect(await screen.findByText(/people list could not be loaded/i)).toBeInTheDocument();
    expect(screen.queryByText("No people in this view")).toBeNull();
    await userEvent.click(screen.getByRole("button", { name: "Try again" }));
    expect(await screen.findByText("Ravi")).toBeInTheDocument();
  });
});
