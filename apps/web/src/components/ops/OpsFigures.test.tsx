import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { opsDashboard } from "../../test/fakes";
import { OpsFigures } from "./OpsFigures";

const figures = (over = {}) => opsDashboard(over).ops!;
const show = (ops = figures(), props: { failed?: boolean; loading?: boolean } = {}) => {
  const onRetry = vi.fn();
  render(<OpsFigures ops={ops} failed={false} loading={false} onRetry={onRetry} {...props} />);
  return onRetry;
};

describe("OpsFigures", () => {
  it("shows jobs by state, waiting on a manager, sync, voice health and the pool", () => {
    show();
    expect(screen.getByRole("region", { name: "Waiting on a manager" })).toHaveTextContent(
      "Oldest 14 min",
    );
    expect(screen.getByRole("region", { name: "Office system sync" })).toHaveTextContent(
      "1 failed",
    );
    expect(screen.getByRole("region", { name: "Voice sessions open" })).toHaveTextContent(
      "5 reconnects in 24 hours",
    );
    expect(screen.getByRole("region", { name: "Open pool" })).toHaveTextContent("Oldest 1 day");
    const states = screen.getByRole("region", { name: "Jobs by state" });
    expect(within(states).getByText("Waiting on a manager").nextSibling).toHaveTextContent("4");
    expect(within(states).getByText("34 jobs")).toBeInTheDocument();
    expect(within(states).getByText("Draft in progress")).toBeInTheDocument();
    expect(states).toHaveTextContent(
      "Draft in progress includes approved drafts waiting for read-back.",
    );
    const voice = screen.getByRole("region", { name: "Voice health" });
    expect(within(voice).getByText("2.0 s")).toBeInTheDocument();
    expect(within(voice).getByText("2.4 s")).toBeInTheDocument();
    expect(within(voice).getByText("66")).toBeInTheDocument();
  });

  it("lists failed sync rows with the reason and the last synced time", () => {
    show();
    const erp = screen.getByRole("region", { name: "Office system updates" });
    expect(within(erp).getByText("Simulated 503 from the office system")).toBeInTheDocument();
    expect(within(erp).getByText("WO-4526")).toBeInTheDocument();
    expect(within(erp).getByText(/Last synced \d+ Dec/)).toBeInTheDocument();
  });

  it("never shows the money of one request, a manager's note or a decision", () => {
    const { container } = render(
      <OpsFigures ops={figures()} failed={false} loading={false} onRetry={() => {}} />,
    );
    expect(screen.queryByRole("button", { name: /approve|reject/i })).not.toBeInTheDocument();
    expect(container).not.toHaveTextContent(/manager.s note|decision|decided/i);
    const techs = screen.getByRole("region", { name: "Technicians now" });
    expect(techs).not.toHaveTextContent("₹");
  });

  it("says what is true when everything is quiet", () => {
    show(
      figures({
        jobs_by_state: {
          open_pool: 0,
          open: 0,
          drafting: 0,
          waiting_on_manager: 0,
          waiting_for_confirmation: 0,
          authorised: 0,
          completion_review: 0,
          completed: 0,
          cancelled: 0,
          total: 0,
        },
        waiting_on_manager: {
          count: 0,
          oldest_seconds: null,
          bands: { under_5_min: 0, from_5_to_15_min: 0, over_15_min: 0 },
        },
        erp: {
          pending: 0,
          failed: 0,
          synced: 5,
          oldest_pending_seconds: null,
          last_synced_at: null,
          failures: [],
        },
        voice: {
          open_sessions: 0,
          sessions_24h: 0,
          reconnects_24h: 0,
          reply_latency_24h: { samples: 0, p50_ms: null, p90_ms: null },
        },
        pool: { count: 0, oldest_seconds: null },
        technicians: [],
        stock_risk: [],
        repeats: [],
        cancellations_7d: { count: 0, released_paise: 0, credit_notes: 0, credit_note_paise: 0 },
        value_by_client_30d: [],
      }),
    );
    expect(screen.getByText("Nothing is waiting")).toBeInTheDocument();
    expect(screen.getByText("No failures")).toBeInTheDocument();
    expect(screen.getByText("There are no jobs yet.")).toBeInTheDocument();
    expect(screen.getByText("No technicians yet.")).toBeInTheDocument();
    expect(screen.getByText("No failed rows.")).toBeInTheDocument();
    expect(screen.getByText("No replies measured in the last 24 hours.")).toBeInTheDocument();
    expect(screen.getByText("Every van and depot can serve a request.")).toBeInTheDocument();
    expect(screen.getByText("No cancellations in 7 days.")).toBeInTheDocument();
    expect(screen.getByText(/Last synced Not available\./)).toBeInTheDocument();
  });

  it("shows 'Not available' for a missing age or time, never zero", () => {
    show(
      figures({
        pool: { count: 2, oldest_seconds: null },
        erp: {
          pending: 1,
          failed: 0,
          synced: 5,
          oldest_pending_seconds: null,
          last_synced_at: null,
          failures: [],
        },
      }),
    );
    expect(screen.getByRole("region", { name: "Open pool" })).toHaveTextContent(
      "Oldest Not available",
    );
    expect(screen.getByText(/Last synced Not available/)).toBeInTheDocument();
  });

  it("shows 'Not available' with a retry when the figures could not be loaded", async () => {
    const onRetry = show(null as never, { failed: true });
    expect(screen.getByRole("alert")).toHaveTextContent("Not available");
    await userEvent.click(screen.getByRole("button", { name: "Try again" }));
    expect(onRetry).toHaveBeenCalled();
  });

  it("draws nothing while loading", () => {
    const { container } = render(
      <OpsFigures ops={null} failed={false} loading onRetry={() => {}} />,
    );
    expect(container).toBeEmptyDOMElement();
  });
});
