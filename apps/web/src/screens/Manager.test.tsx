import { act, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import { ApiError } from "../core/api";
import type { UserAccount } from "../core/auth";
import { approval, fakes, managerDashboard, renderWith } from "../test/fakes";
import { Manager } from "./Manager";

afterEach(() => {
  Reflect.deleteProperty(navigator, "vibrate");
  document.title = "FieldSure";
});

const priya = { language: "hi-en" } as UserAccount;

const open = async () => {
  await userEvent.click(await screen.findByRole("button", { name: "Review and decide" }));
  return screen.findByRole("dialog");
};

describe("Manager screen", () => {
  it("shows the request as a card with why, what, how much and the limits, using names", async () => {
    renderWith(fakes(), <Manager />);
    const card = (await screen.findByRole("heading", { name: "Ravi needs this" })).closest(
      "article",
    )!;
    expect(within(card).getByRole("button", { name: /Review, 1 reason/ })).toBeInTheDocument();
    expect(within(card).getByText(/2 kg R410A refrigerant gas/)).toBeInTheDocument();
    expect(within(card).getByText("Customer pays ₹6,400")).toBeInTheDocument();
    expect(
      within(card).getByRole("img", {
        name: "This request ₹6,400, Technician limit ₹3,000, Client limit ₹8,000",
      }),
    ).toBeInTheDocument();
    expect(
      within(card).getByText(/Pressure transducer: replaced 2 times. Last 19 days ago on WO-4301/),
    ).toBeInTheDocument();
    expect(within(card).queryByRole("button", { name: "APPROVE" })).not.toBeInTheDocument();
  });

  it("explains the flag with the server's rule and evidence, never a bare score", async () => {
    const fake = fakes();
    fake.api.listApprovals.mockResolvedValue({
      ok: true,
      items: [
        approval({
          reasons: [
            {
              rule: "R06",
              severity: "warn",
              code: "REPEAT_REPAIR",
              message: "PT-01 was replaced on WO-4301, 19 days ago",
              options: [],
            },
            {
              rule: "R08",
              severity: "warn",
              code: "TECH_CAP_EXCEEDED",
              message: "Visit charge exceeds technician authority",
              options: [],
            },
          ],
        }),
      ],
    });
    renderWith(fake, <Manager />);
    const dialog = await open();
    expect(
      within(dialog).getByText(/PT-01 was replaced on WO-4301, 19 days ago/),
    ).toBeInTheDocument();
    expect(within(dialog).getByText("The charge is more than Ravi's limit")).toBeInTheDocument();
    expect(within(dialog).getByText("R06")).toBeInTheDocument();
    expect(within(dialog).getByText("R08")).toBeInTheDocument();
    expect(within(dialog).queryByText(/\b\d{2,3}\s*(\/|points)/)).not.toBeInTheDocument();
  });

  it("shows what the agent did on this job, in the manager's language", async () => {
    const fake = fakes();
    fake.api.getJobActions!.mockResolvedValue([
      {
        seq: 1,
        at: "2026-12-05T10:00:00Z",
        kind: "human",
        outcome: "info",
        summary: "Asked the manager to approve version 2",
        code: null,
        reason: null,
        version: 2,
      },
    ]);
    renderWith(fake, <Manager user={priya} />);
    await userEvent.click(await screen.findByRole("button", { name: "Dekho aur decide karo" }));
    expect(await screen.findByRole("heading", { name: "Agent ne kya kiya" })).toBeInTheDocument();
    expect(await screen.findByText("Asked the manager to approve version 2")).toBeInTheDocument();
    expect(fake.api.getJobActions).toHaveBeenCalledWith("WO-4412");
  });

  it("binds the version and short hash into the line under the decision", async () => {
    renderWith(fakes(), <Manager />);
    const dialog = await open();
    expect(
      within(dialog).getByText(/You approve exactly this order.*v2 01234567/),
    ).toBeInTheDocument();
  });

  it("approves the exact revision, closes the sheet and says who has been told", async () => {
    const fake = fakes();
    renderWith(fake, <Manager />);
    const dialog = await open();
    await userEvent.type(within(dialog).getByLabelText("Note (optional)"), "Check wiring");
    await userEvent.click(within(dialog).getByRole("button", { name: "APPROVE" }));
    expect(fake.api.decideApproval).toHaveBeenCalledWith("D-1", {
      version: 2,
      hash: "0123456789abcdef0123",
      decision: "approved",
      note: "Check wiring",
    });
    expect(await screen.findByText("Approved. Ravi has been told.")).toBeInTheDocument();
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  });

  it("can reject with a note without granting approval", async () => {
    const fake = fakes();
    renderWith(fake, <Manager />);
    const dialog = await open();
    await userEvent.click(within(dialog).getByRole("button", { name: "Reject" }));
    expect(fake.api.decideApproval).toHaveBeenCalledWith(
      "D-1",
      expect.objectContaining({ decision: "rejected" }),
    );
    expect(await screen.findByText("Rejected. Ravi has been told.")).toBeInTheDocument();
  });

  it("keeps Approve and Reject apart, styled differently, in the sheet footer", async () => {
    renderWith(fakes(), <Manager />);
    const dialog = await open();
    const approve = within(dialog).getByRole("button", { name: "APPROVE" });
    const reject = within(dialog).getByRole("button", { name: "Reject" });
    expect(approve).toHaveClass("primary", "go");
    expect(reject).toHaveClass("reject");
    expect(reject).not.toHaveClass("go");
    expect(approve.parentElement).toBe(reject.parentElement);
  });

  it("has no refresh button", async () => {
    renderWith(fakes(), <Manager />);
    await screen.findByRole("button", { name: "Review and decide" });
    expect(screen.queryByRole("button", { name: /refresh/i })).not.toBeInTheDocument();
  });

  it("replaces a sheet the technician changed with a clear notice and a way to the new request", async () => {
    const fake = fakes();
    renderWith(fake, <Manager />);
    await open();
    fake.api.listApprovals.mockResolvedValue({
      ok: true,
      items: [approval({ version: 3, canonical_hash: "new-hash" })],
    });
    fake.emit({ event: "approval.superseded", draft_id: "D-1", version: 3 });
    expect(await screen.findByText("Ravi changed the order. See the new one.")).toBeInTheDocument();
    const dialog = screen.getByRole("dialog");
    expect(within(dialog).getByRole("button", { name: "APPROVE" })).toBeDisabled();
    expect(within(dialog).getByRole("button", { name: "Reject" })).toBeDisabled();
    expect(fake.api.decideApproval).not.toHaveBeenCalled();
    await userEvent.click(screen.getByRole("button", { name: "SEE THE NEW ONE" }));
    await waitFor(() =>
      expect(
        within(screen.getByRole("dialog")).getByRole("button", { name: "APPROVE" }),
      ).toBeEnabled(),
    );
  });

  it("does not say 'Approved' on a request that was overtaken by a change after the decision", async () => {
    const fake = fakes();
    renderWith(fake, <Manager />);
    const dialog = await open();
    await userEvent.click(within(dialog).getByRole("button", { name: "APPROVE" }));
    await screen.findByText("Approved. Ravi has been told.");
    fake.api.listApprovals.mockResolvedValue({ ok: true, items: [] });
    fake.emit({ event: "approval.superseded", draft_id: "D-1", version: 3 });
    await waitFor(() => expect(fake.api.listApprovals).toHaveBeenCalledTimes(3));
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    expect(fake.api.decideApproval).toHaveBeenCalledTimes(1);
  });

  it("does not retry a stale approval against a new version", async () => {
    const fake = fakes();
    fake.api.decideApproval.mockRejectedValue(new ApiError(409, "STALE_VERSION", "Draft changed"));
    renderWith(fake, <Manager />);
    const dialog = await open();
    await userEvent.click(within(dialog).getByRole("button", { name: "APPROVE" }));
    expect(await within(dialog).findByText(/changed or was already decided/)).toBeInTheDocument();
    expect(within(dialog).getByRole("button", { name: "APPROVE" })).toBeDisabled();
    expect(fake.api.decideApproval).toHaveBeenCalledTimes(1);
  });

  it("blocks repeated clicks while the decision is saving", async () => {
    const fake = fakes();
    fake.api.decideApproval.mockReturnValue(new Promise(() => {}));
    renderWith(fake, <Manager />);
    const dialog = await open();
    await userEvent.click(within(dialog).getByRole("button", { name: "APPROVE" }));
    expect(within(dialog).getByRole("button", { name: "Saving…" })).toBeDisabled();
    expect(within(dialog).getByRole("button", { name: "Reject" })).toBeDisabled();
    expect(fake.api.decideApproval).toHaveBeenCalledTimes(1);
  });

  it("shows role errors instead of an empty approval queue", async () => {
    const fake = fakes();
    fake.api.listApprovals.mockRejectedValue(
      new ApiError(403, "FORBIDDEN", "Manager role required"),
    );
    renderWith(fake, <Manager />);
    expect(await screen.findByText("Manager role required")).toBeInTheDocument();
    expect(screen.queryByText("Nothing is waiting for you.")).not.toBeInTheDocument();
  });

  it("says plainly when nothing is waiting", async () => {
    const fake = fakes();
    fake.api.listApprovals.mockResolvedValue({ ok: true, items: [] });
    renderWith(fake, <Manager />);
    expect(await screen.findByText("Nothing is waiting for you.")).toBeInTheDocument();
    expect(await screen.findByText("Nothing is waiting")).toBeInTheDocument();
  });

  it("lists requests oldest first with the wait on each", async () => {
    const fake = fakes();
    fake.api.listApprovals.mockResolvedValue({
      ok: true,
      items: [
        approval({
          draft_id: "D-2",
          work_order_id: "WO-4420",
          canonical_hash: "h2",
          requested_at: new Date().toISOString(),
        }),
        approval({ draft_id: "D-1", requested_at: new Date(Date.now() - 180000).toISOString() }),
      ],
    });
    renderWith(fake, <Manager />);
    await screen.findByRole("heading", { name: "Needs your OK (2)" });
    const cards = screen.getAllByRole("article");
    expect(cards[0]).toHaveTextContent("WO-4412");
    expect(cards[0]).toHaveTextContent("3 min");
    expect(cards[1]).toHaveTextContent("WO-4420");
    expect(screen.getAllByRole("button", { name: "Review and decide" }).length).toBe(2);
  });

  it("groups the waiting requests in age bands and marks a late one", async () => {
    const fake = fakes();
    const minutes = (m: number) => new Date(Date.now() - m * 60000).toISOString();
    fake.api.listApprovals.mockResolvedValue({
      ok: true,
      items: [
        approval({ draft_id: "D-1", requested_at: minutes(20) }),
        approval({ draft_id: "D-2", canonical_hash: "h2", requested_at: minutes(8) }),
        approval({ draft_id: "D-3", canonical_hash: "h3", requested_at: minutes(1) }),
      ],
    });
    renderWith(fake, <Manager />);
    const tile = (await screen.findByRole("region", { name: "Waiting for you" }))!;
    expect(within(tile).getByText("Oldest: 20 min")).toBeInTheDocument();
    const bands = within(tile)
      .getAllByRole("listitem")
      .map((li) => li.textContent);
    expect(bands).toEqual(["Under 5 min1", "5 to 15 min1", "Over 15 min1"]);
    expect(screen.getAllByRole("article")[0]).toHaveClass("band-late");
  });

  it("warns and blocks the decision when the connection is down", async () => {
    const fake = fakes();
    renderWith(fake, <Manager />);
    const dialog = await open();
    fake.api.listApprovals.mockRejectedValue(new Error("offline"));
    fake.resync();
    expect(
      await within(dialog).findByText("No connection. Do not decide yet."),
    ).toBeInTheDocument();
    expect(within(dialog).getByRole("button", { name: "APPROVE" })).toBeDisabled();
  });

  it("collapses cancellation updates into one line each, with no approval offered", async () => {
    const fake = fakes();
    fake.api.listApprovals.mockResolvedValue({
      ok: true,
      items: [],
      cancellations: [
        {
          operation_id: "OP-CANCEL-1",
          original_operation_id: "OP-AUTH-1",
          work_order_id: "WO-4412",
          client_name: "Aurora Mall",
          serial_no: "VRF-02",
          reason: "CUSTOMER_DECLINED",
          released_paise: 640000,
          remaining_total_paise: 0,
          committed_at: "2026-12-03T12:00:00Z",
        },
      ],
    });
    renderWith(fake, <Manager />);
    const fold = (await screen.findByText("Customer said no (1)")).closest("details")!;
    expect(fold).not.toHaveAttribute("open");
    expect(
      within(fold).getByText("A part was cancelled on job WO-4412. ₹6,400 comes off. ₹0 is left."),
    ).toBeInTheDocument();
    expect(within(fold).getByText(/No approval needed/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "APPROVE" })).not.toBeInTheDocument();
    expect(fake.api.decideApproval).not.toHaveBeenCalled();
  });

  it("speaks the manager's language", async () => {
    renderWith(fakes(), <Manager user={priya} />);
    expect(await screen.findByRole("heading", { name: "Ravi ko chahiye" })).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Dekho aur decide karo" }));
    const dialog = await screen.findByRole("dialog");
    expect(within(dialog).getByRole("button", { name: "MANZOOR" })).toBeInTheDocument();
    expect(within(dialog).getByRole("button", { name: "Mana karo" })).toBeInTheDocument();
    expect(within(dialog).getByText(/Order badla to manzoori khatam/)).toBeInTheDocument();
  });
});

describe("Manager figures", () => {
  it("shows the figures, the team, repeat repairs and recent decisions", async () => {
    renderWith(
      fakes(),
      <Manager user={{ ...priya, language: "en", region: "Hyderabad" } as UserAccount} />,
    );
    const decided = await screen.findByRole("region", { name: "Decided in 24 hours" });
    expect(within(decided).getByText("3")).toBeInTheDocument();
    expect(within(decided).getByText("2 approved, 1 rejected")).toBeInTheDocument();
    const median = screen.getByRole("region", { name: "Median time to decide" });
    expect(within(median).getByText("3 min")).toBeInTheDocument();
    expect(within(median).getByText("Over 7 days, 6 decisions")).toBeInTheDocument();
    const authorised = screen.getByRole("region", { name: "Authorised, 7 days" });
    expect(within(authorised).getAllByText("₹7,600").length).toBeGreaterThan(0);
    expect(
      within(authorised).getByRole("img", {
        name: "Authorised, 7 days ₹7,600, Your limit ₹50,000",
      }),
    ).toBeInTheDocument();
    const team = screen.getByRole("region", { name: "Your team" });
    expect(within(team).getByText("Ravi")).toBeInTheDocument();
    expect(within(team).getByText("On a call")).toBeInTheDocument();
    expect(within(team).getByText("Suresh")).toBeInTheDocument();
    const repeats = screen.getByRole("region", { name: "Repeat repairs to watch" });
    expect(within(repeats).getByText("Pressure transducer")).toBeInTheDocument();
    const history = screen.getByRole("region", { name: "Decided recently" });
    expect(within(history).getByText("Use depot stock")).toBeInTheDocument();
    expect(screen.getByText(/Hyderabad · Your limit ₹50,000 · 2 on your team/)).toBeInTheDocument();
  });

  it("says plainly when there is no team, no repeat repair, no history and no limit", async () => {
    const fake = fakes();
    fake.api.getDashboard!.mockResolvedValue(
      managerDashboard({
        team: [],
        repeats: [],
        history: [],
        limit_paise: null,
        median_decide_seconds_7d: null,
        decisions_7d: 0,
        decided_24h: { approved: 0, rejected: 0 },
        authorised_7d_paise: 0,
      }),
    );
    renderWith(fake, <Manager />);
    expect(await screen.findByText("No technicians are mapped to you yet.")).toBeInTheDocument();
    expect(
      screen.getByText("No part was replaced twice on one unit in 90 days."),
    ).toBeInTheDocument();
    expect(screen.getByText("Nothing decided yet. Decisions appear here.")).toBeInTheDocument();
    expect(screen.getByText("No limit is set on your profile")).toBeInTheDocument();
    expect(screen.getByText("No decisions in 7 days")).toBeInTheDocument();
  });

  it("shows 'Not available' with a retry for a figure that is null, never zero", async () => {
    const fake = fakes();
    fake.api.getDashboard!.mockResolvedValue(
      managerDashboard({ median_decide_seconds_7d: null, decisions_7d: 4 }),
    );
    renderWith(fake, <Manager />);
    const median = await screen.findByRole("region", { name: "Median time to decide" });
    expect(within(median).getByText("Not available")).toBeInTheDocument();
    expect(median).not.toHaveTextContent(/\b0\b/);
    fake.api.getDashboard!.mockResolvedValue(managerDashboard());
    await userEvent.click(within(median).getByRole("button", { name: "Try again" }));
    expect(await within(median).findByText("3 min")).toBeInTheDocument();
  });

  it("handles a refused dashboard (403) without a crash and keeps the queue working", async () => {
    const fake = fakes();
    fake.api.getDashboard!.mockRejectedValue(new ApiError(403, "FORBIDDEN", "Not allowed"));
    renderWith(fake, <Manager />);
    expect(await screen.findByText(/These figures could not be loaded/)).toBeInTheDocument();
    expect(screen.getAllByText("Not available").length).toBeGreaterThan(0);
    expect(screen.getByRole("heading", { name: "T-17 needs this" })).toBeInTheDocument();
    fake.api.getDashboard!.mockResolvedValue(managerDashboard());
    await userEvent.click(screen.getAllByRole("button", { name: "Try again" })[0]!);
    expect(await screen.findByRole("heading", { name: "Ravi needs this" })).toBeInTheDocument();
  });

  it("loads the figures again on an event and when the stream resyncs", async () => {
    const fake = fakes();
    renderWith(fake, <Manager />);
    await screen.findByRole("region", { name: "Your team" });
    const before = fake.api.getDashboard!.mock.calls.length;
    fake.emit({ event: "approval.decided", draft_id: "D-1" });
    await waitFor(() => expect(fake.api.getDashboard!.mock.calls.length).toBeGreaterThan(before));
    const mid = fake.api.getDashboard!.mock.calls.length;
    fake.resync();
    await waitFor(() => expect(fake.api.getDashboard!.mock.calls.length).toBeGreaterThan(mid));
  });

  it("shows one toast for a new request and none for the ones already waiting", async () => {
    const fake = fakes();
    renderWith(fake, <Manager />);
    await screen.findByRole("button", { name: "Review and decide" });
    expect(screen.queryByText(/New request for/)).not.toBeInTheDocument();
    fake.api.listApprovals.mockResolvedValue({
      ok: true,
      items: [
        approval(),
        approval({ draft_id: "D-2", work_order_id: "WO-4420", canonical_hash: "h2" }),
      ],
    });
    fake.emit({ event: "approval.requested", draft_id: "D-2" });
    expect(await screen.findByText("New request for WO-4420")).toBeInTheDocument();
    fake.resync();
    await waitFor(() => expect(fake.api.listApprovals).toHaveBeenCalledTimes(3));
    expect(screen.getAllByText("New request for WO-4420")).toHaveLength(1);
  });
});

describe("Manager arrival cue", () => {
  const vibrate = () => {
    const fn = vi.fn().mockReturnValue(true);
    Object.defineProperty(navigator, "vibrate", { value: fn, configurable: true });
    return fn;
  };

  it("does not cue the requests that were already waiting when the page opened", async () => {
    const buzz = vibrate();
    renderWith(fakes(), <Manager />);
    await screen.findByRole("button", { name: "Review and decide" });
    expect(buzz).not.toHaveBeenCalled();
    expect(document.title).toBe("(1) Needs your OK");
  });

  it("cues once for a new request, updates the title, and not again on a refresh", async () => {
    const buzz = vibrate();
    const fake = fakes();
    renderWith(fake, <Manager />);
    await screen.findByRole("button", { name: "Review and decide" });
    const next = approval({ draft_id: "D-2", work_order_id: "WO-4420", canonical_hash: "h2" });
    fake.api.listApprovals.mockResolvedValue({ ok: true, items: [approval(), next] });
    fake.emit({ event: "approval.requested", draft_id: "D-2" });
    await waitFor(() => expect(buzz).toHaveBeenCalledTimes(1));
    expect(buzz).toHaveBeenCalledWith([60, 80, 60]);
    await waitFor(() => expect(document.title).toBe("(2) Needs your OK"));
    fake.emit({ event: "draft.patched", draft_id: "D-2" });
    fake.resync();
    await waitFor(() => expect(fake.api.listApprovals).toHaveBeenCalledTimes(4));
    expect(buzz).toHaveBeenCalledTimes(1);
  });

  it("cues for a new version of the same draft, because it is a new request", async () => {
    const buzz = vibrate();
    const fake = fakes();
    renderWith(fake, <Manager />);
    await screen.findByRole("button", { name: "Review and decide" });
    fake.api.listApprovals.mockResolvedValue({
      ok: true,
      items: [approval({ version: 3, canonical_hash: "new" })],
    });
    fake.emit({ event: "approval.requested", draft_id: "D-1", version: 3 });
    await waitFor(() => expect(buzz).toHaveBeenCalledTimes(1));
  });

  it("does not cue when the queue only gets shorter", async () => {
    const buzz = vibrate();
    const fake = fakes();
    renderWith(fake, <Manager />);
    await screen.findByRole("button", { name: "Review and decide" });
    fake.api.listApprovals.mockResolvedValue({ ok: true, items: [] });
    await act(async () => fake.emit({ event: "approval.decided", draft_id: "D-1" }));
    await screen.findByText("Nothing is waiting for you.");
    expect(buzz).not.toHaveBeenCalled();
    expect(document.title).toBe("FieldSure");
  });

  it("holds a screen wake lock while the page is open", async () => {
    const request = vi.fn().mockResolvedValue({
      release: vi.fn().mockResolvedValue(undefined),
      addEventListener: vi.fn(),
    });
    Object.defineProperty(navigator, "wakeLock", { value: { request }, configurable: true });
    renderWith(fakes(), <Manager />);
    await screen.findByRole("button", { name: "Review and decide" });
    expect(request).toHaveBeenCalledWith("screen");
    Reflect.deleteProperty(navigator, "wakeLock");
  });
});
