import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { ApiError, type Api, type ErpDelivery } from "../../core/api";
import { ErpDeliveryPanel } from "./ErpDeliveryPanel";

const row = (over: Partial<ErpDelivery> = {}): ErpDelivery => ({
  event_id: "E1",
  work_order_id: "WO-4412",
  seq: 1,
  kind: "authorise",
  status: "FAILED",
  attempts: 3,
  last_error: "Item PT-01 not found",
  created_at: "2026-12-05T09:00:00Z",
  age_seconds: 900,
  blocked_after: 2,
  ...over,
});

function show(rows: ErpDelivery[], retry = vi.fn().mockResolvedValue({ ok: true })) {
  const onChanged = vi.fn();
  const api = {
    listErpDeliveries: vi.fn().mockResolvedValue(rows),
    retryErpDelivery: retry,
  } as unknown as Api;
  render(<ErpDeliveryPanel api={api} workOrderId="WO-4412" tick={0} onChanged={onChanged} />);
  return { api, onChanged, retry };
}

describe("ErpDeliveryPanel", () => {
  it("shows the error, the tries and what waits behind a failed row", async () => {
    show([row()]);
    expect(await screen.findByText(/Item PT-01 not found/)).toBeInTheDocument();
    expect(screen.getByText("Failed")).toBeInTheDocument();
    expect(screen.getByText(/3 tries/)).toBeInTheDocument();
    expect(screen.getByText("2 later steps are waiting behind it")).toBeInTheDocument();
  });

  it("shows nothing for a job with no failed or stuck delivery, or for other jobs", async () => {
    const { api } = show([row({ work_order_id: "WO-9" })]);
    await waitFor(() => expect(api.listErpDeliveries).toHaveBeenCalled());
    expect(screen.queryByRole("region")).toBeNull();
  });

  it("has no Retry button for a stuck (pending) row", async () => {
    show([row({ status: "PENDING" })]);
    await screen.findByText("Waiting to be sent");
    expect(screen.queryByRole("button", { name: "Retry delivery" })).toBeNull();
  });

  it("asks before retrying, and Cancel sends nothing", async () => {
    const { retry } = show([row()]);
    await userEvent.click(await screen.findByRole("button", { name: "Retry delivery" }));
    expect(screen.getByText(/will not make it twice/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Cancel" }));
    expect(retry).not.toHaveBeenCalled();
    expect(screen.getByRole("button", { name: "Retry delivery" })).toBeInTheDocument();
  });

  it("disables both buttons while saving, then says it started and reloads", async () => {
    let finish: (value: unknown) => void = () => {};
    const retry = vi.fn().mockReturnValue(new Promise((resolve) => (finish = resolve)));
    const { onChanged } = show([row()], retry);
    await userEvent.click(await screen.findByRole("button", { name: "Retry delivery" }));
    await userEvent.click(screen.getByRole("button", { name: "Yes, retry" }));
    expect(retry).toHaveBeenCalledWith("E1");
    expect(screen.getByRole("button", { name: "Retrying…" })).toBeDisabled();
    expect(screen.getByRole("button", { name: "Cancel" })).toBeDisabled();
    finish({ ok: true });
    expect(await screen.findByText(/Retry started/)).toBeInTheDocument();
    expect(onChanged).toHaveBeenCalled();
  });

  it.each([
    [409, /no longer failed/],
    [404, /was not found/],
    [403, /Only Ops/],
    [500, /Could not retry/],
  ])("explains a %s in plain words", async (status, text) => {
    show([row()], vi.fn().mockRejectedValue(new ApiError(status, null, "x")));
    await userEvent.click(await screen.findByRole("button", { name: "Retry delivery" }));
    await userEvent.click(screen.getByRole("button", { name: "Yes, retry" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(text);
  });

  it("says when the status could not be loaded", async () => {
    const api = { listErpDeliveries: vi.fn().mockRejectedValue(new Error("x")) } as unknown as Api;
    render(<ErpDeliveryPanel api={api} workOrderId="WO-4412" tick={0} onChanged={vi.fn()} />);
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Could not load the delivery status.",
    );
  });

  it("renders nothing where the api has no delivery calls (manager and technician)", () => {
    const { container } = render(
      <ErpDeliveryPanel api={{} as Api} workOrderId="WO-4412" tick={0} onChanged={vi.fn()} />,
    );
    expect(container).toBeEmptyDOMElement();
  });

  it("gives Ops the next step for a refused authorisation, and not for a completion", async () => {
    show([row()]);
    expect(await screen.findByText(/refused to reserve the part/)).toBeInTheDocument();
  });

  it("shows no refusal step for another kind of failed delivery", async () => {
    show([row({ kind: "complete" })]);
    await screen.findByText(/Item PT-01 not found/);
    expect(screen.queryByText(/refused to reserve the part/)).not.toBeInTheDocument();
  });
});
