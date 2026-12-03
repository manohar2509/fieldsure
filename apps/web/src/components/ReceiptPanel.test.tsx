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
});
