import { screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { fakes, receipt, renderWith } from "../test/fakes";
import { ReceiptPanel } from "./ReceiptPanel";

describe("ReceiptPanel", () => {
  it("does not claim ERP sync or repair completion for a pending authorisation", async () => {
    const fake = fakes();
    renderWith(fake, <ReceiptPanel operationId="OP-D-1" tick={0} />);
    expect(await screen.findByText(/The repair is not complete yet/)).toBeInTheDocument();
    expect(screen.getByText("Authorisation saved. ERP sync is pending.")).toBeInTheDocument();
    expect(fake.api.getReceipt).toHaveBeenCalledWith("OP-D-1");
  });

  it("shows sync failure while preserving the saved receipt", async () => {
    const fake = fakes();
    const view = receipt();
    view.erp.status = "FAILED";
    view.erp.last_error = "ERP unavailable";
    fake.api.getReceipt.mockResolvedValue(view);
    renderWith(fake, <ReceiptPanel operationId="OP-D-1" tick={0} />);
    expect(await screen.findByText(/ERP sync failed/)).toBeInTheDocument();
    expect(screen.getByText("OP-D-1")).toBeInTheDocument();
  });

  it("distinguishes saved compensation from a refund and pending ERP release", async () => {
    const fake = fakes();
    const view = receipt();
    view.outcome = "LINES_CANCELLED";
    view.receipt = {
      ...view.receipt,
      kind: "cancel",
      original_operation_id: "OP-ORIGINAL",
      released_paise: 640000,
      remaining_total_paise: 0,
    };
    fake.api.getReceipt.mockResolvedValue(view);
    renderWith(fake, <ReceiptPanel operationId="OP-D-1" tick={0} />);
    expect(
      await screen.findByRole("heading", { name: "Cancellation receipt" }),
    ).toBeInTheDocument();
    expect(screen.getByText(/on-hand stock is unchanged/)).toBeInTheDocument();
    expect(screen.getByText("OP-ORIGINAL")).toBeInTheDocument();
    expect(screen.getByText("₹6,400.00")).toBeInTheDocument();
    expect(screen.getByText("₹0.00")).toBeInTheDocument();
    expect(screen.getByText("Cancellation saved. ERP sync is pending.")).toBeInTheDocument();
    expect(screen.queryByText(/Repair authorised/)).not.toBeInTheDocument();
  });
});
