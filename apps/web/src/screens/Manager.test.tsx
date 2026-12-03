import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import { ApiError } from "../core/api";
import { approval, fakes, renderWith } from "../test/fakes";
import { Manager } from "./Manager";

async function selectRequest() {
  await userEvent.click(await screen.findByRole("button", { name: /WO-4412/ }));
}

describe("Manager screen", () => {
  it("shows evidence, units, source and cumulative limits before approving the exact revision", async () => {
    const fake = fakes();
    renderWith(fake, <Manager />);
    await selectRequest();
    expect(screen.getByText("2000 g")).toBeInTheDocument();
    expect(screen.getByText("₹3,000.00")).toBeInTheDocument();
    expect(screen.getByText("₹8,000.00")).toBeInTheDocument();
    await userEvent.type(screen.getByLabelText("Decision note (optional)"), "Check wiring");
    await userEvent.click(screen.getByRole("button", { name: "Approve" }));
    expect(fake.api.decideApproval).toHaveBeenCalledWith("D-1", {
      version: 2,
      hash: "0123456789abcdef0123",
      decision: "approved",
      note: "Check wiring",
    });
    expect(
      await screen.findByText(/Approved\. This decision applies to version 2/),
    ).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Approve" })).toBeDisabled();
  });

  it("can reject with a note without granting approval", async () => {
    const fake = fakes();
    renderWith(fake, <Manager />);
    await selectRequest();
    await userEvent.click(screen.getByRole("button", { name: "Reject" }));
    expect(fake.api.decideApproval).toHaveBeenCalledWith(
      "D-1",
      expect.objectContaining({ decision: "rejected" }),
    );
  });

  it("disables a selected revision when a correction removes it from pending approvals", async () => {
    const fake = fakes();
    renderWith(fake, <Manager />);
    await selectRequest();
    fake.api.listApprovals.mockResolvedValue({
      ok: true,
      items: [approval({ version: 3, canonical_hash: "new-hash" })],
    });
    fake.emit({ event: "approval.superseded", draft_id: "D-1", version: 3 });
    expect(await screen.findByText(/This version is no longer pending/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Approve" })).toBeDisabled();
    expect(fake.api.decideApproval).not.toHaveBeenCalled();
  });

  it("does not retry a stale approval against a new version", async () => {
    const fake = fakes();
    fake.api.decideApproval.mockRejectedValue(new ApiError(409, "STALE_VERSION", "Draft changed"));
    renderWith(fake, <Manager />);
    await selectRequest();
    await userEvent.click(screen.getByRole("button", { name: "Approve" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Review the current request");
    expect(screen.getByRole("button", { name: "Approve" })).toBeDisabled();
    expect(fake.api.decideApproval).toHaveBeenCalledTimes(1);
  });

  it("blocks repeated clicks while the decision is saving", async () => {
    const fake = fakes();
    fake.api.decideApproval.mockReturnValue(new Promise(() => {}));
    renderWith(fake, <Manager />);
    await selectRequest();
    await userEvent.click(screen.getByRole("button", { name: "Approve" }));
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
      expect(screen.queryByText("No approvals waiting.")).not.toBeInTheDocument(),
    );
  });

  it("loads persisted cancellation FYIs without offering an approval", async () => {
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
    expect(await screen.findByText("OP-CANCEL-1")).toBeInTheDocument();
    expect(screen.getByText("₹6,400.00")).toBeInTheDocument();
    expect(screen.getByText("₹0.00")).toBeInTheDocument();
    expect(screen.getByText(/No approval is needed/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Approve" })).not.toBeInTheDocument();
    expect(fake.api.decideApproval).not.toHaveBeenCalled();
    await userEvent.click(screen.getByRole("button", { name: "Refresh requests" }));
    await waitFor(() => expect(fake.api.listApprovals).toHaveBeenCalledTimes(2));
    expect(screen.getByText("OP-CANCEL-1")).toBeInTheDocument();
  });
});
