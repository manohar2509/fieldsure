import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import type { Api, JobContext } from "../../core/api";
import { context } from "../../test/fakes";
import { PartsToOrder } from "./PartsToOrder";

const line = (fulfilment: string) => ({
  reservation_id: "OP-1:2",
  original_operation_id: "OP-1",
  original_line_no: 2,
  part_id: "PT-01",
  name: "Pressure transducer",
  unit: "pc" as const,
  warehouse_id: "PROCUREMENT",
  qty: 1,
  remaining_qty: 1,
  issued_qty: 0,
  dispatched_qty: 0,
  reserve: false,
  rate_paise: 420000,
  billable: true,
  fulfilment,
  eta_days_min: 2,
  eta_days_max: 3,
});

const job = (fulfilment: string): JobContext => ({
  ...context(),
  work_order_version: 3,
  reservation_lines: [line(fulfilment)],
});

describe("PartsToOrder", () => {
  it("shows the request, its state and a Mark received button that sends the version", async () => {
    const markPartReceived = vi.fn().mockResolvedValue({ ok: true });
    const onChanged = vi.fn();
    render(
      <PartsToOrder
        context={job("ordered")}
        api={{ markPartReceived } as unknown as Api}
        onChanged={onChanged}
      />,
    );
    expect(screen.getByText("Pressure transducer")).toBeTruthy();
    expect(screen.getByText("Ordered")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Mark received" }));
    await waitFor(() => expect(onChanged).toHaveBeenCalled());
    expect(markPartReceived).toHaveBeenCalledWith("WO-4412", 2, {
      expected_work_order_version: 3,
      original_operation_id: "OP-1",
    });
  });

  it("offers no button once the part is received", () => {
    render(<PartsToOrder context={job("received")} api={{} as Api} onChanged={vi.fn()} />);
    expect(screen.getByText("Received")).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Mark received" })).toBeNull();
  });

  it("shows nothing for a job without a part to order", () => {
    const { container } = render(
      <PartsToOrder context={context()} api={{} as Api} onChanged={vi.fn()} />,
    );
    expect(container.textContent).toBe("");
  });
});
