import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type { InvoiceView } from "../core/api";
import { ALL_COPY, LANGUAGES } from "../core/copy";
import { InvoiceStatus } from "./InvoiceStatus";

const invoice = (over: Partial<InvoiceView> = {}): InvoiceView => ({
  state: "draft_pending_review",
  mode: "finance_review",
  subtotal_paise: 640000,
  tax_rate_bp: 1800,
  tax_paise: 115200,
  total_paise: 755200,
  gstin: "29ABCDE1234F1Z5",
  place_of_supply: "Karnataka",
  checked_at: null,
  ...over,
});

describe("InvoiceStatus", () => {
  it("shows the state, the charges, GST on its own line and the total", () => {
    render(<InvoiceStatus invoice={invoice()} />);
    expect(screen.getByText("Draft, waiting for office review")).toBeTruthy();
    expect(screen.getByText("GST 18%")).toBeTruthy();
    expect(screen.getByText(/1,152/)).toBeTruthy();
    expect(screen.getByText(/7,552/)).toBeTruthy();
    expect(screen.getByText("29ABCDE1234F1Z5")).toBeTruthy();
  });

  it("shows only the state before the invoice exists, and no money", () => {
    render(<InvoiceStatus invoice={{ state: "not_invoiced" } as InvoiceView} />);
    expect(screen.getByText("Not invoiced yet")).toBeTruthy();
    expect(screen.queryByText("Invoice total")).toBeNull();
  });

  it("shows paid and overdue with their own words and has no control to change them", () => {
    const { rerender } = render(<InvoiceStatus invoice={invoice({ state: "paid" })} />);
    expect(screen.getByText("Paid")).toBeTruthy();
    rerender(<InvoiceStatus invoice={invoice({ state: "overdue" })} />);
    expect(screen.getByText("Overdue")).toBeTruthy();
    expect(screen.queryByRole("button")).toBeNull();
  });

  it("renders nothing for a job that is not completed", () => {
    const { container } = render(<InvoiceStatus invoice={null} />);
    expect(container.textContent).toBe("");
  });

  it("has a word for every state in every language", () => {
    const states = ["not_invoiced", "draft_pending_review", "invoiced", "paid", "overdue"];
    for (const lang of LANGUAGES)
      for (const state of states)
        expect(
          (ALL_COPY[lang].invoice.state as Record<string, string>)[state]?.length,
        ).toBeGreaterThan(0);
  });
});
