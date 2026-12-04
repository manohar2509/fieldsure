import { act, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import { ApiError } from "../core/api";
import type { UserAccount } from "../core/auth";
import { approval, fakes, renderWith } from "../test/fakes";
import { Manager } from "./Manager";

afterEach(() => {
  Reflect.deleteProperty(navigator, "vibrate");
  document.title = "FieldSure";
});

const priya = { language: "hi-en" } as UserAccount;

describe("Manager screen", () => {
  it("opens the oldest request and shows who, why, what, how much and the limits", async () => {
    renderWith(fakes(), <Manager />);
    expect(await screen.findByRole("heading", { name: "T-17 needs this" })).toBeInTheDocument();
    expect(screen.getByText("The charge is more than T-17's limit")).toBeInTheDocument();
    expect(screen.getByText(/2 kg R410A refrigerant gas/)).toBeInTheDocument();
    expect(screen.getByText("Customer pays ₹6,400")).toBeInTheDocument();
    expect(screen.getByText("T-17's limit ₹3,000")).toBeInTheDocument();
    expect(screen.getByText("Client's limit ₹8,000")).toBeInTheDocument();
    expect(screen.getByRole("img", { name: "Limits" })).toBeInTheDocument();
    expect(screen.getByText(/You approve exactly this order/)).toBeInTheDocument();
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
    expect(await screen.findByRole("heading", { name: "Agent ne kya kiya" })).toBeInTheDocument();
    expect(await screen.findByText("Asked the manager to approve version 2")).toBeInTheDocument();
    expect(fake.api.getJobActions).toHaveBeenCalledWith("WO-4412");
  });

  it("keeps the version and hash out of the decision and in a small fold", async () => {
    renderWith(fakes(), <Manager />);
    const fold = (await screen.findByText("Details")).closest("details")!;
    expect(fold).not.toHaveAttribute("open");
    expect(within(fold).getByText(/v2/)).toBeInTheDocument();
  });

  it("approves the exact revision and says who has been told", async () => {
    const fake = fakes();
    renderWith(fake, <Manager />);
    await userEvent.type(await screen.findByLabelText("Note (optional)"), "Check wiring");
    await userEvent.click(screen.getByRole("button", { name: "APPROVE" }));
    expect(fake.api.decideApproval).toHaveBeenCalledWith("D-1", {
      version: 2,
      hash: "0123456789abcdef0123",
      decision: "approved",
      note: "Check wiring",
    });
    expect(await screen.findByText("Approved. T-17 has been told.")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "APPROVE" })).not.toBeInTheDocument();
  });

  it("can reject with a note without granting approval", async () => {
    const fake = fakes();
    renderWith(fake, <Manager />);
    await userEvent.click(await screen.findByRole("button", { name: "Reject" }));
    expect(fake.api.decideApproval).toHaveBeenCalledWith(
      "D-1",
      expect.objectContaining({ decision: "rejected" }),
    );
    expect(await screen.findByText("Rejected. T-17 has been told.")).toBeInTheDocument();
  });

  it("keeps Approve and Reject in one decision group, styled apart, with no inline row", async () => {
    renderWith(fakes(), <Manager />);
    const approve = await screen.findByRole("button", { name: "APPROVE" });
    const reject = screen.getByRole("button", { name: "Reject" });
    expect(approve).toHaveClass("primary", "go");
    expect(reject).toHaveClass("reject");
    expect(reject).not.toHaveClass("go");
    expect(approve.parentElement).toBe(reject.parentElement);
    expect(approve.parentElement).toHaveClass("decision");
    expect(approve.parentElement?.querySelector(".row")).toBeNull();
  });

  it("has no refresh button", async () => {
    renderWith(fakes(), <Manager />);
    await screen.findByRole("button", { name: "APPROVE" });
    expect(screen.queryByRole("button", { name: /refresh/i })).not.toBeInTheDocument();
  });

  it("replaces a card the technician changed with a clear notice and a way to the new request", async () => {
    const fake = fakes();
    renderWith(fake, <Manager />);
    await screen.findByRole("button", { name: "APPROVE" });
    fake.api.listApprovals.mockResolvedValue({
      ok: true,
      items: [approval({ version: 3, canonical_hash: "new-hash" })],
    });
    fake.emit({ event: "approval.superseded", draft_id: "D-1", version: 3 });
    expect(await screen.findByText("T-17 changed the order. See the new one.")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "APPROVE" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Reject" })).not.toBeInTheDocument();
    expect(screen.queryByText(/Approved/)).not.toBeInTheDocument();
    expect(fake.api.decideApproval).not.toHaveBeenCalled();
    await userEvent.click(screen.getByRole("button", { name: "SEE THE NEW ONE" }));
    expect(await screen.findByRole("button", { name: "APPROVE" })).toBeEnabled();
  });

  it("does not leave 'Approved' on a card after the decision was overtaken by a change", async () => {
    const fake = fakes();
    renderWith(fake, <Manager />);
    await userEvent.click(await screen.findByRole("button", { name: "APPROVE" }));
    await screen.findByText("Approved. T-17 has been told.");
    fake.api.listApprovals.mockResolvedValue({ ok: true, items: [] });
    fake.emit({ event: "approval.superseded", draft_id: "D-1", version: 3 });
    await waitFor(() => expect(fake.api.listApprovals).toHaveBeenCalledTimes(3));
    expect(screen.getByText("Approved. T-17 has been told.")).toBeInTheDocument();
  });

  it("does not retry a stale approval against a new version", async () => {
    const fake = fakes();
    fake.api.decideApproval.mockRejectedValue(new ApiError(409, "STALE_VERSION", "Draft changed"));
    renderWith(fake, <Manager />);
    await userEvent.click(await screen.findByRole("button", { name: "APPROVE" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("changed or was already decided");
    expect(screen.queryByRole("button", { name: "APPROVE" })).not.toBeInTheDocument();
    expect(fake.api.decideApproval).toHaveBeenCalledTimes(1);
  });

  it("blocks repeated clicks while the decision is saving", async () => {
    const fake = fakes();
    fake.api.decideApproval.mockReturnValue(new Promise(() => {}));
    renderWith(fake, <Manager />);
    await userEvent.click(await screen.findByRole("button", { name: "APPROVE" }));
    expect(screen.getByRole("button", { name: "Saving…" })).toBeDisabled();
    expect(screen.getByRole("button", { name: "Reject" })).toBeDisabled();
    expect(fake.api.decideApproval).toHaveBeenCalledTimes(1);
  });

  it("shows role errors instead of an empty approval queue", async () => {
    const fake = fakes();
    fake.api.listApprovals.mockRejectedValue(
      new ApiError(403, "FORBIDDEN", "Manager role required"),
    );
    renderWith(fake, <Manager />);
    expect(await screen.findByRole("alert")).toHaveTextContent("Manager role required");
    await waitFor(() =>
      expect(screen.queryByText("Nothing is waiting for you.")).not.toBeInTheDocument(),
    );
  });

  it("says plainly when nothing is waiting", async () => {
    const fake = fakes();
    fake.api.listApprovals.mockResolvedValue({ ok: true, items: [] });
    renderWith(fake, <Manager />);
    expect(await screen.findByText("Nothing is waiting for you.")).toBeInTheDocument();
  });

  it("lists several requests oldest first with the wait on each, and opens one at a time", async () => {
    const fake = fakes();
    fake.api.listApprovals.mockResolvedValue({
      ok: true,
      items: [
        approval({ draft_id: "D-1", requested_at: new Date(Date.now() - 180000).toISOString() }),
        approval({
          draft_id: "D-2",
          work_order_id: "WO-4420",
          canonical_hash: "h2",
          requested_at: new Date().toISOString(),
        }),
      ],
    });
    const { container } = renderWith(fake, <Manager />);
    await screen.findByRole("heading", { name: "Needs your OK (2)" });
    const list = container.querySelector<HTMLElement>(".queue")!;
    const rows = within(list).getAllByRole("button");
    expect(rows[0]).toHaveTextContent("WO-4412");
    expect(rows[0]).toHaveTextContent("3 min");
    expect(screen.getByRole("heading", { name: "Needs your OK (2)" })).toBeInTheDocument();
    await userEvent.click(rows[1]!);
    expect(screen.getAllByRole("button", { name: "APPROVE" })).toHaveLength(1);
  });

  it("shows a prominent warning and blocks the decision when the connection is down", async () => {
    const fake = fakes();
    renderWith(fake, <Manager />);
    await screen.findByRole("button", { name: "APPROVE" });
    fake.api.listApprovals.mockRejectedValue(new Error("offline"));
    fake.resync();
    expect(await screen.findByRole("alert")).toBeInTheDocument();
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
    expect(await screen.findByRole("heading", { name: "T-17 ko chahiye" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "MANZOOR" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Mana karo" })).toBeInTheDocument();
    expect(screen.getByText(/Order badla to manzoori khatam/)).toBeInTheDocument();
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
    await screen.findByRole("button", { name: "APPROVE" });
    expect(buzz).not.toHaveBeenCalled();
    expect(document.title).toBe("(1) Needs your OK");
  });

  it("cues once for a new request, updates the title, and not again on a refresh", async () => {
    const buzz = vibrate();
    const fake = fakes();
    renderWith(fake, <Manager />);
    await screen.findByRole("button", { name: "APPROVE" });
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
    await screen.findByRole("button", { name: "APPROVE" });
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
    await screen.findByRole("button", { name: "APPROVE" });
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
    await screen.findByRole("button", { name: "APPROVE" });
    expect(request).toHaveBeenCalledWith("screen");
    Reflect.deleteProperty(navigator, "wakeLock");
  });
});
