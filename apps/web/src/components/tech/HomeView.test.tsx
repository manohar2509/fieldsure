import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import type { DispatchWorkOrder } from "../../core/api";
import { copyFor, type Lang } from "../../core/copy";
import { job } from "../../test/fakes";
import { HomeView } from "./HomeView";

const pool = (over: Partial<DispatchWorkOrder> = {}): DispatchWorkOrder => ({
  work_order_id: "WO-5000",
  client_id: "C-1",
  client_name: "Lakeside Mall",
  serial_no: "SN-9",
  equipment_model: "VRF",
  assigned_to: null,
  assigned_to_name: null,
  status: "open",
  tech_cap_paise: 0,
  version: 1,
  priority: "urgent",
  notes: null,
  created_by: null,
  created_at: "2026-12-05T00:00:00Z",
  symptom: "Outdoor unit trips on high pressure",
  site_name: "East Block",
  site_address: "Plot 12, Madhapur",
  contact_name: "Anil Rao",
  contact_phone: "+91 555 010 4412",
  scheduled_from: null,
  scheduled_to: null,
  sla_due_at: "2026-12-05T09:00:00Z",
  details_version: 1,
  ...over,
});

function view(props: Partial<Parameters<typeof HomeView>[0]> = {}, lang: Lang = "en") {
  return render(
    <HomeView
      jobs={[]}
      copy={copyFor(lang)}
      onOpen={vi.fn()}
      onStart={vi.fn()}
      onClaim={vi.fn()}
      {...props}
    />,
  );
}

describe("HomeView", () => {
  it("puts jobs that need the technician first, under their own heading", () => {
    view({
      jobs: [
        job({ work_order_id: "WO-1", client_name: "Calm Client", phase: "DRAFTING" }),
        job({ work_order_id: "WO-2", client_name: "Waiting Client", phase: "AWAITING_APPROVAL" }),
      ],
    });
    const headings = screen.getAllByRole("heading", { level: 2 }).map((h) => h.textContent);
    expect(headings.slice(0, 2)).toEqual(["Needs you now", "Other jobs (1)"]);
    const now = screen.getByRole("heading", { name: "Needs you now" }).closest("section")!;
    expect(within(now).getByText("Waiting Client")).toBeInTheDocument();
    expect(within(now).getByText("Waiting for the manager")).toBeInTheDocument();
    expect(within(now).queryByText("Calm Client")).not.toBeInTheDocument();
  });

  it("does not show a needs-you section when nothing needs the technician", () => {
    view({ jobs: [job({ phase: "DRAFTING" })] });
    expect(screen.queryByText("Needs you now")).not.toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Today's jobs" })).toBeInTheDocument();
  });

  it("opens a job from its card", async () => {
    const onOpen = vi.fn();
    view({ jobs: [job({ work_order_id: "WO-7" }), job({ work_order_id: "WO-8" })], onOpen });
    await userEvent.click(screen.getAllByRole("button", { name: /^Open / })[1]!);
    expect(onOpen).toHaveBeenCalledWith("WO-8");
  });

  it("keeps jobs to claim in a separate section with a claim button", async () => {
    const onClaim = vi.fn();
    view({ jobs: [job()], availableJobs: [pool()], onClaim });
    const section = screen
      .getByRole("heading", { name: "Available to claim (1)" })
      .closest("section")!;
    expect(within(section).getByText("Urgent")).toBeInTheDocument();
    await userEvent.click(within(section).getByRole("button", { name: "Claim" }));
    expect(onClaim).toHaveBeenCalledWith("WO-5000");
  });

  it("says what is true and what happens next when there is no job", () => {
    view({ jobs: [] });
    expect(screen.getByRole("heading", { name: "No job right now" })).toBeInTheDocument();
    expect(screen.getByText(/New jobs show up here/)).toBeInTheDocument();
  });

  it.each([
    ["hi-en", "Abhi koi kaam nahi"],
    ["te-en", "Ippudu pani ledu"],
  ] as const)("has the empty state in %s", (lang, text) => {
    view({ jobs: [] }, lang);
    expect(screen.getByRole("heading", { name: text })).toBeInTheDocument();
  });

  it("shows the symptom on each card, or says there is none", () => {
    view({
      jobs: [
        job({ work_order_id: "WO-1", client_name: "A Client", symptom: "No cold air" }),
        job({ work_order_id: "WO-2", client_name: "B Client", symptom: null }),
      ],
    });
    expect(screen.getByText("No cold air")).toBeInTheDocument();
    expect(screen.getByText("No symptom recorded")).toBeInTheDocument();
  });

  it("marks an open job that is past its due time, and says it in Hinglish", () => {
    view(
      { jobs: [job({ client_name: "Late Client", sla_due_at: "2020-01-01T00:00:00Z" })] },
      "hi-en",
    );
    expect(screen.getByText("Der ho gayi")).toBeInTheDocument();
  });

  it("does not show a late mark for a job that is not due yet", () => {
    view({ jobs: [job({ sla_due_at: "2999-01-01T00:00:00Z" })] });
    expect(screen.queryByText("Overdue")).toBeNull();
  });

  it("shows no contact on a job in the pool", () => {
    view({ availableJobs: [pool({ contact_phone: null, symptom: "Fan noise" })] });
    expect(screen.getByText("Fan noise")).toBeInTheDocument();
    expect(screen.queryByText(/555/)).toBeNull();
  });
});
