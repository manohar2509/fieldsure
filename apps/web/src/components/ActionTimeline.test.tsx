import { screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { fakes, renderWith } from "../test/fakes";
import { ActionTimeline } from "./ActionTimeline";

const at = "2026-12-05T10:00:00Z";
const rows = [
  {
    seq: 1,
    at,
    kind: "heard",
    outcome: "info",
    summary: 'Heard: "teen kilo gas"',
    code: null,
    reason: null,
    version: null,
  },
  {
    seq: 2,
    at,
    kind: "tool_call",
    outcome: "info",
    summary: "Asked to change the order: add 3 kg R410A gas",
    code: null,
    reason: null,
    version: null,
  },
  {
    seq: 3,
    at,
    kind: "decision",
    outcome: "refused",
    summary: "The server refused it",
    code: "INSUFFICIENT_STOCK",
    reason: "there is not enough stock",
    version: null,
  },
  {
    seq: 4,
    at,
    kind: "human",
    outcome: "info",
    summary: "Asked the manager to approve version 2",
    code: null,
    reason: null,
    version: 2,
  },
  {
    seq: 5,
    at,
    kind: "human",
    outcome: "info",
    summary: "The manager approved version 2",
    code: null,
    reason: null,
    version: 2,
  },
  {
    seq: 6,
    at,
    kind: "commit",
    outcome: "allowed",
    summary: "Saved. The repair is authorised",
    code: null,
    reason: null,
    version: 2,
  },
];

describe("ActionTimeline", () => {
  it("shows every step in order with the refusal reason in plain words", async () => {
    const fake = fakes();
    fake.api.getJobActions!.mockResolvedValue(rows);
    renderWith(fake, <ActionTimeline workOrderId="WO-4412" tick={0} />);
    const list = await screen.findByRole("list");
    const items = within(list).getAllByRole("listitem");
    expect(items).toHaveLength(6);
    expect(items[0]).toHaveTextContent('Heard: "teen kilo gas"');
    expect(items[1]).toHaveTextContent("Agent asked");
    expect(items[2]).toHaveTextContent("Refused: there is not enough stock (INSUFFICIENT_STOCK)");
    expect(items[5]).toHaveTextContent("Saved. The repair is authorised");
    expect(fake.api.getJobActions!).toHaveBeenCalledWith("WO-4412");
  });

  it("keeps only the last five rows when compact", async () => {
    const fake = fakes();
    fake.api.getJobActions!.mockResolvedValue(rows);
    renderWith(fake, <ActionTimeline workOrderId="WO-4412" tick={0} compact title="Agent did" />);
    expect(await screen.findByRole("heading", { name: "Agent did" })).toBeInTheDocument();
    expect(screen.getAllByRole("listitem")).toHaveLength(5);
    expect(screen.queryByText(/teen kilo gas/)).not.toBeInTheDocument();
  });

  it("says nothing was recorded when there are no rows", async () => {
    const fake = fakes();
    renderWith(fake, <ActionTimeline workOrderId="WO-4412" tick={0} />);
    expect(await screen.findByText("Nothing recorded yet.")).toBeInTheDocument();
  });

  it("shows the error when the rows cannot be loaded", async () => {
    const fake = fakes();
    fake.api.getJobActions!.mockRejectedValue(new Error("Could not load this."));
    renderWith(fake, <ActionTimeline workOrderId="WO-4412" tick={0} />);
    expect(await screen.findByRole("alert")).toHaveTextContent("Could not load this.");
  });
});
