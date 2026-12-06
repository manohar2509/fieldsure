import { screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type { TimelineEntry } from "../core/api";
import { fakes, renderWith } from "../test/fakes";
import { JobTimeline } from "./JobTimeline";

const entry = (over: Partial<TimelineEntry>): TimelineEntry => ({
  id: "x",
  at: "2026-12-06T09:00:00Z",
  kind: "created",
  summary: "Job created",
  actor_role: null,
  actor_name: null,
  note: null,
  error: null,
  refs: [],
  ...over,
});

function withEntries(entries: TimelineEntry[], truncated = false) {
  const fake = fakes();
  fake.api.getJobTimeline!.mockResolvedValue({
    work_order_id: "WO-4412",
    audience: "internal",
    entries,
    truncated,
  });
  return fake;
}

describe("JobTimeline", () => {
  it("asks for the internal timeline and lists entries in the order given", async () => {
    const fake = withEntries([
      entry({ id: "1", actor_name: "Asha" }),
      entry({ id: "2", kind: "approved", actor_name: "Priya", note: "Go ahead" }),
      entry({ id: "3", kind: "erp_synced", refs: ["Sales Invoice SINV-7"] }),
    ]);
    renderWith(fake, <JobTimeline workOrderId="WO-4412" tick={0} />);
    const items = within(await screen.findByRole("list")).getAllByRole("listitem");
    expect(fake.api.getJobTimeline).toHaveBeenCalledWith("WO-4412", "internal");
    expect(items).toHaveLength(3);
    expect(items[0]).toHaveTextContent("Job created");
    expect(items[0]).toHaveTextContent("by Asha");
    expect(items[1]).toHaveTextContent("Go ahead");
    expect(items[2]).toHaveTextContent("Sales Invoice SINV-7");
  });

  it("shows no note, name or error when the server sent none (Ops view of a decision)", async () => {
    const fake = withEntries([entry({ id: "2", kind: "rejected", actor_role: "manager" })]);
    renderWith(fake, <JobTimeline workOrderId="WO-4412" tick={0} />);
    const item = await screen.findByRole("listitem");
    expect(item).toHaveTextContent("Said no");
    expect(item.querySelector("q")).toBeNull();
    expect(item).not.toHaveTextContent("by ");
  });

  it("keeps only the last six entries when compact, and says when older ones are cut", async () => {
    const many = Array.from({ length: 9 }, (_, i) => entry({ id: String(i), kind: "read_back" }));
    renderWith(withEntries(many, true), <JobTimeline workOrderId="WO-4412" tick={0} compact />);
    expect(await screen.findAllByRole("listitem")).toHaveLength(6);
    expect(screen.getByText("Older entries are not shown.")).toBeInTheDocument();
  });

  it("shows loading, then the empty line", async () => {
    renderWith(fakes(), <JobTimeline workOrderId="WO-4412" tick={0} />);
    expect(screen.getByText("Loading the history")).toBeInTheDocument();
    expect(await screen.findByText("Nothing recorded yet.")).toBeInTheDocument();
  });

  it("shows a plain error and no list when the load fails", async () => {
    const fake = fakes();
    fake.api.getJobTimeline!.mockRejectedValue(new Error("boom"));
    renderWith(fake, <JobTimeline workOrderId="WO-4412" tick={0} />);
    await waitFor(() => expect(screen.getByRole("alert")).toHaveTextContent("Could not load"));
    expect(screen.queryByRole("list")).toBeNull();
  });
});
