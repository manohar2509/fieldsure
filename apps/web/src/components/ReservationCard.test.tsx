import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { context } from "../test/fakes";
import { ReservationCard } from "./ReservationCard";

describe("ReservationCard", () => {
  it("shows unused scope and separates dispatched stock without issuing a mutation", () => {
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
    expect(screen.getByText("1500 g")).toBeInTheDocument();
    expect(screen.getByText("500 g")).toBeInTheDocument();
    expect(screen.getByText("₹6,400.00")).toBeInTheDocument();
    expect(screen.getByText(/tell the voice assistant/)).toBeInTheDocument();
    expect(screen.queryByRole("button")).not.toBeInTheDocument();
  });

  it("does not imply that an uncommitted draft has reserved stock", () => {
    render(<ReservationCard context={context()} />);
    expect(screen.queryByRole("heading")).not.toBeInTheDocument();
  });
});
