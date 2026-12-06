import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { ApiError, type Api, type InvoiceReview } from "../../core/api";
import { InvoiceReviewPanel } from "./InvoiceReviewPanel";

const row = (over: Partial<InvoiceReview> = {}): InvoiceReview => ({
  work_order_id: "WO-4412",
  client_id: "CL-01",
  client_name: "Sunrise Hospital",
  state: "draft_pending_review",
  mode: "finance_review",
  subtotal_paise: 640000,
  tax_rate_bp: 1800,
  tax_paise: 115200,
  total_paise: 755200,
  gstin: null,
  place_of_supply: null,
  erp_name: "SINV-1",
  reviewed_by: null,
  created_at: "2026-12-06T10:00:00Z",
  ...over,
});

describe("InvoiceReviewPanel", () => {
  it("lists a draft with GST on its own line and submits it", async () => {
    const submitInvoice = vi.fn().mockResolvedValue({ ok: true, replayed: false });
    const listInvoices = vi.fn().mockResolvedValue([row()]);
    const onChanged = vi.fn();
    render(
      <InvoiceReviewPanel
        api={{ listInvoices, submitInvoice } as unknown as Api}
        tick={0}
        onChanged={onChanged}
      />,
    );
    expect(await screen.findByText("GST 18%")).toBeTruthy();
    expect(screen.getByText("Not given")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Submit invoice" }));
    await waitFor(() => expect(onChanged).toHaveBeenCalled());
    expect(submitInvoice).toHaveBeenCalledWith("WO-4412");
  });

  it("says plainly when the office may not submit", async () => {
    const submitInvoice = vi.fn().mockRejectedValue(new ApiError(403, null, "no"));
    render(
      <InvoiceReviewPanel
        api={{ listInvoices: vi.fn().mockResolvedValue([row()]), submitInvoice } as unknown as Api}
        tick={0}
        onChanged={vi.fn()}
      />,
    );
    fireEvent.click(await screen.findByRole("button", { name: "Submit invoice" }));
    expect((await screen.findByRole("alert")).textContent).toContain("Only the office");
  });

  it("shows an empty state and a load failure", async () => {
    const { unmount } = render(
      <InvoiceReviewPanel
        api={{ listInvoices: vi.fn().mockResolvedValue([]) } as unknown as Api}
        tick={0}
        onChanged={vi.fn()}
      />,
    );
    expect(await screen.findByText("No invoice is waiting for review.")).toBeTruthy();
    unmount();
    render(
      <InvoiceReviewPanel
        api={{ listInvoices: vi.fn().mockRejectedValue(new Error("x")) } as unknown as Api}
        tick={0}
        onChanged={vi.fn()}
      />,
    );
    expect((await screen.findByRole("alert")).textContent).toContain("Could not load");
  });

  it("checks the GSTIN format before it saves the client details, and saves a good one", async () => {
    const setClientTax = vi.fn().mockResolvedValue({ ok: true });
    render(
      <InvoiceReviewPanel
        api={
          {
            listInvoices: vi.fn().mockResolvedValue([row()]),
            setClientTax,
          } as unknown as Api
        }
        tick={0}
        onChanged={vi.fn()}
      />,
    );
    fireEvent.click(await screen.findByRole("button", { name: "Client tax details" }));
    const box = screen.getByLabelText("GSTIN (15 characters)");
    fireEvent.change(box, { target: { value: "NOT-A-GSTIN" } });
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    expect((await screen.findByRole("alert")).textContent).toContain("not a GSTIN");
    expect(setClientTax).not.toHaveBeenCalled();
    fireEvent.change(box, { target: { value: "29abcde1234f1z5" } });
    fireEvent.change(screen.getByLabelText("Place of supply"), { target: { value: "Karnataka" } });
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() =>
      expect(setClientTax).toHaveBeenCalledWith("CL-01", {
        gstin: "29ABCDE1234F1Z5",
        place_of_supply: "Karnataka",
      }),
    );
  });

  it("renders nothing when the API has no invoice routes", () => {
    const { container } = render(
      <InvoiceReviewPanel api={{} as Api} tick={0} onChanged={vi.fn()} />,
    );
    expect(container.textContent).toBe("");
  });
});
