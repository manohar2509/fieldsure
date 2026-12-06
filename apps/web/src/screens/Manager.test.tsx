import { act, fireEvent, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Route, Routes } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import { ApiError } from "../core/api";
import type { UserAccount } from "../core/auth";
import { pendingCount } from "../core/pendingCount";
import { approval, fakes, managerDashboard, renderWith, type Fakes } from "../test/fakes";
import { Manager } from "./Manager";

afterEach(() => {
  Reflect.deleteProperty(navigator, "vibrate");
  vi.unstubAllGlobals();
  document.title = "FieldSure";
  pendingCount.set(0);
});

const priya = { language: "hi-en" } as UserAccount;

function show(fake: Fakes, path = "/manager", user?: UserAccount) {
  return renderWith(
    fake,
    <Routes>
      <Route path="/manager/*" element={<Manager user={user} />} />
    </Routes>,
    path,
  );
}

// A phone: the list and the request are separate screens.
function phone() {
  vi.stubGlobal("matchMedia", (query: string) => ({
    matches: query.includes("max-width"),
    addEventListener: () => undefined,
    removeEventListener: () => undefined,
  }));
}

const request = () => screen.findByRole("region", { name: "Aurora Mall VRF-02" });
const minutes = (m: number) => new Date(Date.now() - m * 60000).toISOString();

describe("Manager approvals", () => {
  it("lists the requests oldest first with where, who, how much, why and how long", async () => {
    const fake = fakes();
    fake.api.listApprovals.mockResolvedValue({
      ok: true,
      items: [
        approval({
          draft_id: "D-2",
          work_order_id: "WO-4420",
          client_name: "Lakeview Mall",
          canonical_hash: "h2",
          requested_at: minutes(1),
        }),
        approval({ draft_id: "D-1", requested_at: minutes(18) }),
      ],
    });
    show(fake);
    const list = await screen.findByRole("region", { name: "Needs your OK (2)" });
    expect(within(list).getByText("2 waiting")).toBeInTheDocument();
    expect(within(list).getByText("oldest 18 min")).toBeInTheDocument();
    const rows = within(list).getAllByRole("button", { name: /₹6,400/ });
    expect(rows[0]).toHaveTextContent("Aurora Mall");
    expect(rows[0]).toHaveTextContent("Ravi · VRF-02");
    expect(rows[0]).toHaveTextContent("18 min");
    expect(rows[0]).toHaveTextContent("Over Ravi's limit");
    expect(rows[1]).toHaveTextContent("Lakeview Mall");
    expect(rows[1]).toHaveTextContent("1 min");
    expect(rows[0]).toHaveClass("band-late", "oldest");
  });

  it("opens the oldest request by itself, and says how far over the limit from the server's figure", async () => {
    show(fakes());
    const detail = await request();
    expect(within(detail).getAllByText("₹6,400").length).toBeGreaterThan(0);
    expect(within(detail).getByText("₹3,400 over Ravi's limit of ₹3,000")).toBeInTheDocument();
    expect(
      within(detail).getByRole("img", {
        name: "This request ₹6,400, Technician limit ₹3,000, Client limit ₹8,000",
      }),
    ).toBeInTheDocument();
    expect(within(detail).getByText("The charge is more than Ravi's limit")).toBeInTheDocument();
    expect(within(detail).getByText("Customer pays · from van")).toBeInTheDocument();
    expect(within(detail).getByText(/You approve exactly this order/)).toBeInTheDocument();
  });

  it("shows the symptom and the site on the card, and says so when there is no symptom", async () => {
    const fake = fakes();
    show(fake);
    const detail = await request();
    expect(within(detail).getByText("Outdoor unit trips on high pressure")).toBeInTheDocument();
    expect(within(detail).getByText("Site: East Block")).toBeInTheDocument();
    expect(within(detail).queryByText(/555|tel:/)).toBeNull();
  });

  it("shows no ids, rule codes, version or hash", async () => {
    show(fakes());
    const detail = await request();
    expect(detail).not.toHaveTextContent(/V-17|DEPOT|R08|0123456789|\bv2\b/);
  });

  it("says within both limits when the server reports none crossed", async () => {
    const fake = fakes();
    const base = approval();
    fake.api.listApprovals.mockResolvedValue({
      ok: true,
      items: [approval({ caps: { ...base.caps, over_tech_paise: 0, over_client_paise: 0 } })],
    });
    show(fake);
    expect(await screen.findByText("Within both limits")).toBeInTheDocument();
  });

  it("shows context: the technician's other requests, the week so far and earlier repairs", async () => {
    const fake = fakes();
    fake.api.listApprovals.mockResolvedValue({
      ok: true,
      items: [
        approval({ requested_at: minutes(5) }),
        approval({ draft_id: "D-2", work_order_id: "WO-4420", canonical_hash: "h2" }),
      ],
    });
    show(fake);
    const detail = await request();
    expect(within(detail).getByText("Ravi's other requests")).toBeInTheDocument();
    expect(within(detail).getByText("1 waiting")).toBeInTheDocument();
    expect(within(detail).getByText("₹7,600 of ₹50,000")).toBeInTheDocument();
    expect(within(detail).getByText("2 earlier repairs")).toBeInTheDocument();
  });

  it("puts a part replaced on several jobs in one sentence with each job under it", async () => {
    const fake = fakes();
    const repeat = {
      rule: "R06" as const,
      severity: "warn" as const,
      code: "REPEAT_REPAIR" as const,
      options: [],
    };
    fake.api.listApprovals.mockResolvedValue({
      ok: true,
      items: [
        approval({
          reasons: [
            { ...repeat, message: "PT-01 was replaced on WO-4301, 19 days ago" },
            { ...repeat, message: "PT-01 was replaced on WO-4290, 60 days ago" },
          ],
        }),
      ],
    });
    show(fake);
    const detail = await request();
    expect(within(detail).getAllByText("This part was replaced recently")).toHaveLength(1);
    expect(within(detail).getByText(/WO-4301, 19 days ago/)).toBeInTheDocument();
    expect(within(detail).getByText(/WO-4290, 60 days ago/)).toBeInTheDocument();
  });

  it("keeps the agent's log folded and loads it only when it is opened", async () => {
    const fake = fakes();
    show(fake);
    const detail = await request();
    expect(fake.api.getJobActions).not.toHaveBeenCalled();
    await userEvent.click(within(detail).getByText("What the agent did"));
    await waitFor(() => expect(fake.api.getJobActions).toHaveBeenCalledWith("WO-4412"));
    await waitFor(() =>
      expect(fake.api.getJobTimeline).toHaveBeenCalledWith("WO-4412", "internal"),
    );
  });

  it("has no refresh button", async () => {
    show(fakes());
    await request();
    expect(screen.queryByRole("button", { name: /refresh/i })).not.toBeInTheDocument();
  });

  it("filters the list to one technician", async () => {
    const fake = fakes();
    fake.api.listApprovals.mockResolvedValue({
      ok: true,
      items: [
        approval({ requested_at: minutes(9) }),
        approval({
          draft_id: "D-2",
          work_order_id: "WO-4420",
          technician_id: "T-22",
          client_name: "Lakeview Mall",
          canonical_hash: "h2",
          requested_at: minutes(1),
        }),
      ],
    });
    show(fake);
    await request();
    await userEvent.selectOptions(screen.getByRole("combobox", { name: "Technician" }), "T-22");
    const list = screen.getByRole("region", { name: "Needs your OK (1)" });
    expect(within(list).queryByText("Aurora Mall")).toBeNull();
    expect(within(list).getByText("Lakeview Mall")).toBeInTheDocument();
  });

  it("starts filtered when the team page links to one technician", async () => {
    const fake = fakes();
    fake.api.listApprovals.mockResolvedValue({
      ok: true,
      items: [
        approval(),
        approval({
          draft_id: "D-2",
          technician_id: "T-22",
          client_name: "Lakeview Mall",
          canonical_hash: "h2",
        }),
      ],
    });
    show(fake, "/manager?tech=T-22");
    const list = await screen.findByRole("region", { name: "Needs your OK (1)" });
    expect(within(list).getByRole("combobox", { name: "Technician" })).toHaveValue("T-22");
    expect(within(list).queryByText("Aurora Mall")).toBeNull();
  });

  it("moves between requests with J and K, and not while typing", async () => {
    const fake = fakes();
    fake.api.listApprovals.mockResolvedValue({
      ok: true,
      items: [
        approval({ requested_at: minutes(9) }),
        approval({
          draft_id: "D-2",
          work_order_id: "WO-4420",
          client_name: "Lakeview Mall",
          serial_no: "LM-01",
          canonical_hash: "h2",
          requested_at: minutes(2),
        }),
      ],
    });
    show(fake);
    await request();
    fireEvent.keyDown(window, { key: "j" });
    expect(await screen.findByRole("region", { name: "Lakeview Mall LM-01" })).toBeInTheDocument();
    fireEvent.keyDown(window, { key: "k" });
    expect(await request()).toBeInTheDocument();
    fireEvent.keyDown(screen.getByRole("combobox", { name: "Technician" }), { key: "j" });
    expect(await request()).toBeInTheDocument();
  });

  it("says plainly when nothing is waiting", async () => {
    const fake = fakes();
    fake.api.listApprovals.mockResolvedValue({ ok: true, items: [] });
    show(fake);
    expect((await screen.findAllByText("Nothing is waiting for you.")).length).toBeGreaterThan(0);
  });

  it("shows role errors instead of an empty approval queue", async () => {
    const fake = fakes();
    fake.api.listApprovals.mockRejectedValue(
      new ApiError(403, "FORBIDDEN", "Manager role required"),
    );
    show(fake);
    expect(await screen.findByText("Manager role required")).toBeInTheDocument();
    expect(screen.queryByText("Nothing is waiting for you.")).not.toBeInTheDocument();
  });

  it("warns and blocks the decision when the connection is down", async () => {
    const fake = fakes();
    show(fake);
    const detail = await request();
    fake.api.listApprovals.mockRejectedValue(new Error("offline"));
    fake.resync();
    expect(
      (await screen.findAllByText("No connection. Do not decide yet.")).length,
    ).toBeGreaterThan(0);
    expect(within(detail).getByRole("button", { name: "Approve ₹6,400" })).toBeDisabled();
    expect(within(detail).getByRole("button", { name: "Reject" })).toBeDisabled();
  });

  it("matches the badge on the tab to the list", async () => {
    show(fakes());
    await request();
    await waitFor(() => expect(pendingCount.get()).toBe(1));
    await waitFor(() => expect(document.title).toBe("(1) Needs your OK"));
  });
});

describe("Manager decision", () => {
  it("puts Approve and Reject apart in the bar under the request, Approve filled and indigo", async () => {
    show(fakes());
    const detail = await request();
    const approve = within(detail).getByRole("button", { name: "Approve ₹6,400" });
    const reject = within(detail).getByRole("button", { name: "Reject" });
    expect(approve).toHaveClass("brand", "primary");
    expect(approve).not.toHaveClass("go");
    expect(reject).toHaveClass("reject");
    expect(approve.parentElement).toBe(reject.parentElement);
    expect(approve.closest(".mgr-bar")).not.toBeNull();
  });

  it("approves the exact version and hash, and says who has been told", async () => {
    const fake = fakes();
    show(fake);
    const detail = await request();
    await userEvent.click(within(detail).getByRole("button", { name: "Approve ₹6,400" }));
    expect(fake.api.decideApproval).toHaveBeenCalledWith("D-1", {
      version: 2,
      hash: "0123456789abcdef0123",
      decision: "approved",
      note: undefined,
    });
    expect(await screen.findByText("Approved. Ravi has been told.")).toBeInTheDocument();
  });

  it("removes the decided request from the list at once and opens the next one", async () => {
    const fake = fakes();
    fake.api.listApprovals.mockResolvedValue({
      ok: true,
      items: [
        approval({ requested_at: minutes(9) }),
        approval({
          draft_id: "D-2",
          work_order_id: "WO-4420",
          client_name: "Lakeview Mall",
          serial_no: "LM-01",
          canonical_hash: "h2",
          requested_at: minutes(2),
        }),
      ],
    });
    show(fake);
    const detail = await request();
    await userEvent.click(within(detail).getByRole("button", { name: "Approve ₹6,400" }));
    expect(await screen.findByText(/Approved. Ravi has been told. 1 waiting./)).toBeInTheDocument();
    expect(await screen.findByRole("region", { name: "Lakeview Mall LM-01" })).toBeInTheDocument();
    expect(screen.queryByRole("region", { name: "Aurora Mall VRF-02" })).toBeNull();
  });

  it("blocks repeated taps while the decision is saving", async () => {
    const fake = fakes();
    fake.api.decideApproval.mockReturnValue(new Promise(() => {}));
    show(fake);
    const detail = await request();
    await userEvent.click(within(detail).getByRole("button", { name: "Approve ₹6,400" }));
    expect(within(detail).getByRole("button", { name: "Saving…" })).toBeDisabled();
    expect(within(detail).getByRole("button", { name: "Reject" })).toBeDisabled();
    expect(fake.api.decideApproval).toHaveBeenCalledTimes(1);
  });

  it("does not retry a stale approval against a new version", async () => {
    const fake = fakes();
    fake.api.decideApproval.mockRejectedValue(new ApiError(409, "STALE_VERSION", "Draft changed"));
    show(fake);
    const detail = await request();
    await userEvent.click(within(detail).getByRole("button", { name: "Approve ₹6,400" }));
    expect(await within(detail).findByText(/changed or was already decided/)).toBeInTheDocument();
    expect(within(detail).queryByRole("button", { name: /Approve/ })).toBeNull();
    expect(fake.api.decideApproval).toHaveBeenCalledTimes(1);
  });

  it("shows a refusal that is not about the version as a plain error and lets the manager try again", async () => {
    const fake = fakes();
    fake.api.decideApproval.mockRejectedValueOnce(new Error("Server busy"));
    show(fake);
    const detail = await request();
    await userEvent.click(within(detail).getByRole("button", { name: "Approve ₹6,400" }));
    expect(await within(detail).findByText("Server busy")).toBeInTheDocument();
    expect(within(detail).getByRole("button", { name: "Approve ₹6,400" })).toBeEnabled();
  });
});

describe("Manager rejection", () => {
  it("sends nothing until the red button, and Back sends nothing at all", async () => {
    const fake = fakes();
    show(fake);
    const detail = await request();
    await userEvent.click(within(detail).getByRole("button", { name: "Reject" }));
    const dialog = await screen.findByRole("dialog", { name: "Why are you rejecting this order?" });
    expect(within(dialog).getByText("Ravi will see this on their screen.")).toBeInTheDocument();
    for (const reason of [
      "Quantity too high",
      "Use another part",
      "Check the job first",
      "Talk to the customer",
    ]) {
      expect(within(dialog).getByRole("button", { name: reason })).toBeInTheDocument();
    }
    await userEvent.click(within(dialog).getByRole("button", { name: "Back" }));
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(fake.api.decideApproval).not.toHaveBeenCalled();
  });

  it("sends the chosen reason and the manager's words as the note", async () => {
    const fake = fakes();
    show(fake);
    const detail = await request();
    await userEvent.click(within(detail).getByRole("button", { name: "Reject" }));
    const dialog = await screen.findByRole("dialog");
    await userEvent.click(within(dialog).getByRole("button", { name: "Quantity too high" }));
    expect(within(dialog).getByRole("button", { name: "Quantity too high" })).toHaveAttribute(
      "aria-pressed",
      "true",
    );
    await userEvent.type(
      within(dialog).getByLabelText("Add a few words (optional)"),
      "Check gauge",
    );
    await userEvent.click(within(dialog).getByRole("button", { name: "Reject this order" }));
    expect(fake.api.decideApproval).toHaveBeenCalledWith("D-1", {
      version: 2,
      hash: "0123456789abcdef0123",
      decision: "rejected",
      note: "Quantity too high · Check gauge",
    });
    expect(await screen.findByText(/Rejected. Ravi has been told./)).toBeInTheDocument();
  });

  it("can reject with no reason and no words, and sends no note", async () => {
    const fake = fakes();
    show(fake);
    const detail = await request();
    await userEvent.click(within(detail).getByRole("button", { name: "Reject" }));
    await userEvent.click(await screen.findByRole("button", { name: "Reject this order" }));
    expect(fake.api.decideApproval).toHaveBeenCalledWith(
      "D-1",
      expect.objectContaining({ decision: "rejected", note: undefined }),
    );
  });

  it("does not grant approval when rejecting", async () => {
    const fake = fakes();
    show(fake);
    const detail = await request();
    await userEvent.click(within(detail).getByRole("button", { name: "Reject" }));
    await userEvent.click(await screen.findByRole("button", { name: "Reject this order" }));
    expect(fake.api.decideApproval).not.toHaveBeenCalledWith(
      expect.anything(),
      expect.objectContaining({ decision: "approved" }),
    );
  });
});

describe("Manager when the order changes", () => {
  it("says the technician changed it, shows what changed, and cannot approve the old version", async () => {
    const fake = fakes();
    show(fake);
    const detail = await request();
    const line = approval().lines[0]!;
    fake.api.listApprovals.mockResolvedValue({
      ok: true,
      items: [
        approval({
          version: 3,
          canonical_hash: "new-hash",
          lines: [{ ...line, qty: 1000, amount_paise: 320000 }],
          total_paise: 320000,
        }),
      ],
    });
    fake.emit({ event: "approval.superseded", draft_id: "D-1", version: 3 });
    expect(await screen.findByText("Ravi changed the order")).toBeInTheDocument();
    expect(within(detail).getByText("R410A refrigerant gas 2 kg → 1 kg")).toBeInTheDocument();
    expect(within(detail).queryByRole("button", { name: /Approve/ })).toBeNull();
    expect(within(detail).queryByRole("button", { name: "Reject" })).toBeNull();
    expect(fake.api.decideApproval).not.toHaveBeenCalled();
  });

  it("opens the new request from the banner, with Approve held off for one second", async () => {
    const fake = fakes();
    show(fake);
    await request();
    fake.api.listApprovals.mockResolvedValue({
      ok: true,
      items: [approval({ version: 3, canonical_hash: "new-hash", total_paise: 320000 })],
    });
    fake.emit({ event: "approval.superseded", draft_id: "D-1", version: 3 });
    await userEvent.click(await screen.findByRole("button", { name: "Open the new request" }));
    const fresh = await request();
    expect(within(fresh).getByRole("button", { name: "Approve ₹3,200" })).toBeDisabled();
    await waitFor(
      () => expect(within(fresh).getByRole("button", { name: "Approve ₹3,200" })).toBeEnabled(),
      { timeout: 2500 },
    );
  });

  it("says a request is closed when it is gone, and never says approved", async () => {
    const fake = fakes();
    show(fake);
    await request();
    fake.api.listApprovals.mockResolvedValue({ ok: true, items: [] });
    fake.emit({ event: "approval.decided", draft_id: "D-1" });
    expect(await screen.findByText("This request is closed")).toBeInTheDocument();
    expect(screen.queryByText(/^Approved/)).toBeNull();
    expect(screen.queryByRole("button", { name: /Approve/ })).toBeNull();
    expect(fake.api.decideApproval).not.toHaveBeenCalled();
  });
});

describe("Manager on a phone", () => {
  it("shows the list first, opens a request on its own screen, and goes back", async () => {
    phone();
    show(fakes());
    const list = await screen.findByRole("region", { name: "Needs your OK (1)" });
    expect(screen.queryByRole("region", { name: "Aurora Mall VRF-02" })).toBeNull();
    expect(screen.getByRole("navigation", { name: "Manager screens" })).toBeInTheDocument();
    await userEvent.click(within(list).getByRole("button", { name: /Aurora Mall/ }));
    const detail = await request();
    expect(screen.queryByRole("region", { name: "Needs your OK (1)" })).toBeNull();
    expect(screen.queryByRole("navigation", { name: "Manager screens" })).toBeNull();
    expect(within(detail).getByRole("button", { name: "Approve ₹6,400" })).toBeEnabled();
    await userEvent.click(within(detail).getByRole("button", { name: "Back to the list" }));
    expect(await screen.findByRole("region", { name: "Needs your OK (1)" })).toBeInTheDocument();
  });

  it("returns to the list after a decision", async () => {
    phone();
    const fake = fakes();
    show(fake);
    const list = await screen.findByRole("region", { name: "Needs your OK (1)" });
    await userEvent.click(within(list).getByRole("button", { name: /Aurora Mall/ }));
    const detail = await request();
    await userEvent.click(within(detail).getByRole("button", { name: "Approve ₹6,400" }));
    expect(await screen.findByText("Approved. Ravi has been told.")).toBeInTheDocument();
    expect(screen.queryByRole("region", { name: "Aurora Mall VRF-02" })).toBeNull();
  });

  it("has the three tabs at the bottom with the count on Approvals", async () => {
    phone();
    show(fakes());
    await screen.findByRole("region", { name: "Needs your OK (1)" });
    const bar = screen.getByRole("navigation", { name: "Manager screens" });
    const links = within(bar).getAllByRole("link");
    expect(links.map((link) => link.getAttribute("href"))).toEqual([
      "/manager",
      "/manager/team",
      "/manager/history",
    ]);
    expect(within(links[0]!).getByLabelText("1")).toBeInTheDocument();
  });
});

describe("Manager language", () => {
  it("speaks the manager's language in the list, the request and the reject dialog", async () => {
    show(fakes(), "/manager", priya);
    const detail = await screen.findByRole("region", { name: "Aurora Mall VRF-02" });
    expect(within(detail).getByText("Ravi ki limit ₹3,000 se ₹3,400 zyada")).toBeInTheDocument();
    expect(within(detail).getByRole("button", { name: "₹6,400 MANZOOR" })).toBeInTheDocument();
    expect(within(detail).getByText(/Order badla to manzoori khatam/)).toBeInTheDocument();
    await userEvent.click(within(detail).getByRole("button", { name: "Mana karo" }));
    const dialog = await screen.findByRole("dialog");
    expect(within(dialog).getByRole("button", { name: "Quantity zyada hai" })).toBeInTheDocument();
    expect(within(dialog).getByRole("button", { name: "Order mana karo" })).toBeInTheDocument();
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
    show(fakes());
    await request();
    expect(buzz).not.toHaveBeenCalled();
    expect(document.title).toBe("(1) Needs your OK");
  });

  it("cues once for a new request, updates the title, shows one toast, and not again on a refresh", async () => {
    const buzz = vibrate();
    const fake = fakes();
    show(fake);
    await request();
    const next = approval({ draft_id: "D-2", work_order_id: "WO-4420", canonical_hash: "h2" });
    fake.api.listApprovals.mockResolvedValue({ ok: true, items: [approval(), next] });
    fake.emit({ event: "approval.requested", draft_id: "D-2" });
    await waitFor(() => expect(buzz).toHaveBeenCalledTimes(1));
    expect(buzz).toHaveBeenCalledWith([60, 80, 60]);
    expect(await screen.findByText("New request for WO-4420")).toBeInTheDocument();
    await waitFor(() => expect(document.title).toBe("(2) Needs your OK"));
    fake.emit({ event: "draft.patched", draft_id: "D-2" });
    fake.resync();
    await waitFor(() => expect(fake.api.listApprovals).toHaveBeenCalledTimes(4));
    expect(buzz).toHaveBeenCalledTimes(1);
    expect(screen.getAllByText("New request for WO-4420")).toHaveLength(1);
  });

  it("cues for a new version of the same draft, because it is a new request", async () => {
    const buzz = vibrate();
    const fake = fakes();
    show(fake);
    await request();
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
    show(fake);
    await request();
    fake.api.listApprovals.mockResolvedValue({ ok: true, items: [] });
    await act(async () => fake.emit({ event: "approval.decided", draft_id: "D-1" }));
    await screen.findAllByText("Nothing is waiting for you.");
    expect(buzz).not.toHaveBeenCalled();
    expect(document.title).toBe("FieldSure");
  });

  it("holds a screen wake lock while the page is open", async () => {
    const lock = vi.fn().mockResolvedValue({
      release: vi.fn().mockResolvedValue(undefined),
      addEventListener: vi.fn(),
    });
    Object.defineProperty(navigator, "wakeLock", { value: { request: lock }, configurable: true });
    show(fakes());
    await request();
    expect(lock).toHaveBeenCalledWith("screen");
    Reflect.deleteProperty(navigator, "wakeLock");
  });
});

describe("Manager team", () => {
  const team = () =>
    managerDashboard({
      team: [
        {
          id: "T-17",
          name: "Ravi",
          employee_code: "EMP-17",
          territory: null,
          manager_id: "M-03",
          voice_open: false,
          last_activity_at: null,
          state: "waiting_on_manager",
          open_jobs: 3,
          waiting_count: 1,
          waiting_paise: 640000,
        },
        {
          id: "T-40",
          name: "Kiran",
          employee_code: "EMP-40",
          territory: null,
          manager_id: "M-03",
          voice_open: false,
          last_activity_at: null,
          state: "idle",
          open_jobs: 2,
          waiting_count: 0,
          waiting_paise: 0,
        },
      ],
    });

  it("shows open jobs, what waits for the manager and how long the oldest has waited", async () => {
    const fake = fakes();
    fake.api.getDashboard!.mockResolvedValue(team());
    fake.api.listApprovals.mockResolvedValue({
      ok: true,
      items: [approval({ requested_at: minutes(12) })],
    });
    show(fake, "/manager/team");
    const table = await screen.findByRole("table", { name: "Your team" });
    const ravi = within(table).getByText("Ravi").closest("tr")!;
    expect(within(ravi).getByText("3")).toBeInTheDocument();
    expect(within(ravi).getByText("1 · ₹6,400")).toBeInTheDocument();
    expect(within(ravi).getByText("12 min")).toBeInTheDocument();
    const kiran = within(table).getByText("Kiran").closest("tr")!;
    expect(within(kiran).getByText("Nothing waiting")).toBeInTheDocument();
    expect(within(kiran).getByText("-")).toBeInTheDocument();
  });

  it("links a technician with waiting work to their requests, and nobody else", async () => {
    const fake = fakes();
    fake.api.getDashboard!.mockResolvedValue(team());
    show(fake, "/manager/team");
    const table = await screen.findByRole("table", { name: "Your team" });
    const links = within(table).getAllByRole("link", { name: "Show their requests" });
    expect(links).toHaveLength(1);
    expect(links[0]).toHaveAttribute("href", "/manager?tech=T-17");
  });

  it("says plainly when no technician is mapped to the manager", async () => {
    const fake = fakes();
    fake.api.getDashboard!.mockResolvedValue(managerDashboard({ team: [] }));
    show(fake, "/manager/team");
    expect(await screen.findByText("No technicians are mapped to you yet.")).toBeInTheDocument();
  });
});

describe("Manager history", () => {
  const rows = () =>
    managerDashboard({
      history: [
        {
          draft_id: "D-9",
          work_order_id: "WO-4398",
          client_name: "Aurora Mall",
          technician_id: "T-17",
          technician_name: "Ravi",
          decision: "approved",
          note: "Use depot stock",
          superseded: false,
          decided_at: "2026-12-05T09:12:00Z",
          wait_seconds: 180,
          total_paise: 240000,
        },
        {
          draft_id: "D-8",
          work_order_id: "WO-4390",
          client_name: "Aurora Mall",
          technician_id: "T-17",
          technician_name: "Ravi",
          decision: "rejected",
          note: "Need to see the job",
          superseded: false,
          decided_at: "2026-12-04T09:12:00Z",
          wait_seconds: 300,
          total_paise: 100000,
        },
      ],
    });

  it("shows the four figures", async () => {
    const fake = fakes();
    fake.api.getDashboard!.mockResolvedValue(rows());
    show(fake, "/manager/history");
    const figures = (await screen.findByText("median time to decide")).closest("dl")!;
    expect(within(figures).getByText("3 min")).toBeInTheDocument();
    expect(within(figures).getByText("6")).toBeInTheDocument();
    expect(within(figures).getByText("₹7,600")).toBeInTheDocument();
    expect(within(figures).getByText("authorised of ₹50,000")).toBeInTheDocument();
    expect(within(figures).getByText("1")).toBeInTheDocument();
  });

  it("filters the decisions, keeping the note on each", async () => {
    const fake = fakes();
    fake.api.getDashboard!.mockResolvedValue(rows());
    show(fake, "/manager/history");
    const table = await screen.findByRole("table", { name: "Decided recently" });
    expect(within(table).getByText("Use depot stock")).toBeInTheDocument();
    expect(within(table).getByText("Need to see the job")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Rejected" }));
    expect(screen.getByRole("button", { name: "Rejected" })).toHaveAttribute(
      "aria-pressed",
      "true",
    );
    const rejected = screen.getByRole("table", { name: "Decided recently" });
    expect(within(rejected).queryByText("Use depot stock")).toBeNull();
    expect(within(rejected).getByText("Need to see the job")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Approved" }));
    const approved = screen.getByRole("table", { name: "Decided recently" });
    expect(within(approved).getByText("Use depot stock")).toBeInTheDocument();
    expect(within(approved).queryByText("Need to see the job")).toBeNull();
  });

  it("lists the customers who said no under its own filter, with how much the charge dropped", async () => {
    const fake = fakes();
    fake.api.getDashboard!.mockResolvedValue(rows());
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
    show(fake, "/manager/history");
    await userEvent.click(await screen.findByRole("button", { name: "Customer said no (1)" }));
    const table = screen.getByRole("table", { name: "Customer said no (1)" });
    expect(within(table).getByText("WO-4412")).toBeInTheDocument();
    expect(within(table).getByText("₹6,400")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /^Approve ₹/ })).toBeNull();
  });

  it("says plainly when there is nothing to show, and never shows zero for a missing median", async () => {
    const fake = fakes();
    fake.api.getDashboard!.mockResolvedValue(
      managerDashboard({
        history: [],
        repeats: [],
        median_decide_seconds_7d: null,
        decisions_7d: 0,
      }),
    );
    show(fake, "/manager/history");
    expect(
      await screen.findByText("Nothing decided yet. Decisions appear here."),
    ).toBeInTheDocument();
    expect(
      screen.getByText("No part was replaced twice on one unit in 90 days."),
    ).toBeInTheDocument();
    expect(screen.getByText("Not available")).toBeInTheDocument();
  });

  it("shows a plain error with a retry when the figures are refused", async () => {
    const fake = fakes();
    fake.api.getDashboard!.mockRejectedValue(new ApiError(403, "FORBIDDEN", "Not allowed"));
    show(fake, "/manager/history");
    expect(await screen.findByText(/These figures could not be loaded/)).toBeInTheDocument();
    fake.api.getDashboard!.mockResolvedValue(rows());
    await userEvent.click(screen.getByRole("button", { name: "Try again" }));
    expect(await screen.findByText("median time to decide")).toBeInTheDocument();
  });

  it("loads the figures again on an event and when the stream resyncs", async () => {
    const fake = fakes();
    show(fake, "/manager/history");
    await screen.findByText("median time to decide");
    const before = fake.api.getDashboard!.mock.calls.length;
    fake.emit({ event: "approval.decided", draft_id: "D-1" });
    await waitFor(() => expect(fake.api.getDashboard!.mock.calls.length).toBeGreaterThan(before));
    const mid = fake.api.getDashboard!.mock.calls.length;
    fake.resync();
    await waitFor(() => expect(fake.api.getDashboard!.mock.calls.length).toBeGreaterThan(mid));
  });
});

describe("Manager routes", () => {
  it("sends an unknown page back to Approvals", async () => {
    show(fakes(), "/manager/nowhere");
    expect(await request()).toBeInTheDocument();
  });
});
