import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { context } from "../test/fakes";
import { ReservationCard } from "./ReservationCard";

describe("ReservationCard", () => {
  it("shows what is still reserved in kilos, without ids, and issues no mutation", () => {
    const job = {
      ...context(),
      status: "authorised",
      source_operation_id: "OP-AUTH-1",
      work_order_version: 2,
      estimate_paise: 640000,
      reservation_lines: [
        {
          reservation_id: "RES-AUTH-1",
          original_operation_id: "OP-AUTH-1",
          original_line_no: 1,
          part_id: "RF-410A",
          name: "R410A refrigerant gas",
          unit: "g" as const,
          warehouse_id: "V-17",
          qty: 2000,
          remaining_qty: 1800,
          issued_qty: 200,
          dispatched_qty: 300,
          reserve: true,
          rate_paise: 320,
          billable: true,
        },
      ],
    };
    render(<ReservationCard context={job} />);
    expect(screen.getByText(/1\.5 kg unused/)).toBeInTheDocument();
    expect(screen.getByText(/from van/)).toBeInTheDocument();
    expect(screen.getByText("Customer total ₹6,400")).toBeInTheDocument();
    expect(document.body.textContent).not.toMatch(/RF-410A|V-17|RES-AUTH|OP-AUTH/);
    expect(screen.queryByRole("button")).not.toBeInTheDocument();
  });

  it("leaves out a line with nothing left to cancel", () => {
    const job = {
      ...context(),
      status: "authorised",
      source_operation_id: "OP-AUTH-1",
      reservation_lines: [
        {
          reservation_id: "R1",
          original_operation_id: "OP-AUTH-1",
          original_line_no: 1,
          part_id: "RF-410A",
          name: "R410A refrigerant gas",
          unit: "g" as const,
          warehouse_id: "V-17",
          qty: 2000,
          remaining_qty: 300,
          issued_qty: 1700,
          dispatched_qty: 300,
          reserve: true,
          rate_paise: 320,
          billable: true,
        },
      ],
    };
    render(<ReservationCard context={job} />);
    expect(screen.queryByText(/R410A/)).not.toBeInTheDocument();
  });

  it("does not imply that an uncommitted draft has reserved stock", () => {
    render(<ReservationCard context={context()} />);
    expect(screen.queryByRole("heading")).not.toBeInTheDocument();
  });
});
