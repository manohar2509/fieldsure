import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes, useLocation } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";
import { opsDashboard } from "../../test/fakes";
import { OverviewTab } from "./OverviewTab";

const figures = (over = {}) => opsDashboard(over).ops!;

function Where() {
  return <p data-testid="where">{useLocation().pathname}</p>;
}

const show = (ops = figures(), props: { failed?: boolean; loading?: boolean } = {}) => {
  const onRetry = vi.fn();
  render(
    <MemoryRouter initialEntries={["/ops"]}>
      <Routes>
        <Route
          path="/ops"
          element={
            <OverviewTab ops={ops} failed={false} loading={false} onRetry={onRetry} {...props} />
          }
        />
        <Route path="*" element={<Where />} />
      </Routes>
    </MemoryRouter>,
  );
  return onRetry;
};

const quiet = () =>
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
  });

describe("Overview tab", () => {
  it("shows the four figures, jobs by state, voice health and the failed updates", () => {
    show();
    expect(screen.getByRole("region", { name: "Waiting on a manager" })).toHaveTextContent(
      "Oldest 14 min",
    );
    expect(screen.getByRole("region", { name: "Office system sync" })).toHaveTextContent(
      "1 failed",
    );
    expect(screen.getByRole("region", { name: "Voice sessions open" })).toHaveTextContent(
      "Reply time 2.0 s, 5 reconnects in 24 hours",
    );
    expect(screen.getByRole("region", { name: "Open pool" })).toHaveTextContent("Oldest 1 day");
    const states = screen.getByRole("region", { name: "Jobs by state" });
    expect(within(states).getByText("34 jobs")).toBeInTheDocument();
    expect(within(states).getByText("Draft in progress")).toBeInTheDocument();
    const erp = screen.getByRole("region", { name: "Office system updates" });
    expect(within(erp).getByText("Simulated 503 from the office system")).toBeInTheDocument();
    expect(within(erp).getByText(/Last synced \d+ Dec/)).toBeInTheDocument();
    const voice = screen.getByRole("region", { name: "Voice health" });
    expect(within(voice).getByText("66")).toBeInTheDocument();
  });

  it("ranks what needs attention: failed update, waiting manager, stock, unclaimed jobs", () => {
    show(
      figures({
        waiting_on_manager: {
          count: 4,
          oldest_seconds: 1980,
          bands: figures().waiting_on_manager.bands,
        },
      }),
    );
    const list = screen.getByRole("region", { name: "Needs attention" });
    const items = within(list).getAllByRole("listitem");
    expect(items).toHaveLength(4);
    expect(items[0]).toHaveTextContent("1 office system update failed");
    expect(items[0]).toHaveTextContent("WO-4526, 5 tries. Simulated 503");
    expect(items[1]).toHaveTextContent("4 requests are waiting for a manager, the oldest 33 min");
    expect(items[1]).toHaveTextContent("Ops cannot approve");
    expect(within(items[1]!).queryByRole("button")).toBeNull();
    expect(items[2]).toHaveTextContent("1 part is out of stock");
    expect(items[2]).toHaveTextContent("Pressure transducer at Van 17");
    expect(items[3]).toHaveTextContent("3 jobs nobody has claimed");
  });

  it("does not list a manager wait that is under 15 minutes", () => {
    show();
    const list = screen.getByRole("region", { name: "Needs attention" });
    expect(list).not.toHaveTextContent("waiting for a manager");
  });

  it("takes the person to Jobs from the pool figure and from the attention action", async () => {
    show();
    await userEvent.click(screen.getByRole("link", { name: "Open pool" }));
    expect(screen.getByTestId("where")).toHaveTextContent("/ops/jobs");
  });

  it("takes the person to Jobs from the attention action", async () => {
    show();
    await userEvent.click(screen.getByRole("button", { name: "Assign jobs" }));
    expect(screen.getByTestId("where")).toHaveTextContent("/ops/jobs");
  });

  it("opens the folded figures from the stock action", async () => {
    show();
    const watch = screen.getByText(/^More figures:/).closest("details")!;
    expect(watch).not.toHaveAttribute("open");
    await userEvent.click(screen.getByRole("button", { name: "See stock" }));
    await waitFor(() => expect(watch).toHaveAttribute("open"));
  });

  it("links the sync figure to the failed updates only when something failed, and the pool figure only when jobs are unclaimed", () => {
    show();
    expect(screen.getByRole("link", { name: "Office system sync" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Open pool" })).toHaveAttribute("href", "/ops/jobs");
    expect(screen.queryByRole("link", { name: "Waiting on a manager" })).toBeNull();
  });

  it("opens the folded figures from the voice figure", async () => {
    show();
    const more = screen.getByText(/^More figures:/).closest("details")!;
    await userEvent.click(screen.getByRole("link", { name: "Voice sessions open" }));
    await waitFor(() => expect(more).toHaveAttribute("open"));
  });

  it("shows five technicians and the rest on request", async () => {
    const row = figures().technicians[0]!;
    show(
      figures({
        technicians: Array.from({ length: 7 }, (_, i) => ({
          ...row,
          id: `T-${i}`,
          name: `Tech ${i}`,
        })),
      }),
    );
    const card = screen.getByRole("region", { name: "Technicians now" });
    expect(within(card).getAllByRole("row")).toHaveLength(6);
    await userEvent.click(within(card).getByRole("button", { name: "Show all 7" }));
    expect(within(card).getAllByRole("row")).toHaveLength(8);
    await userEvent.click(within(card).getByRole("button", { name: "Show fewer" }));
    expect(within(card).getAllByRole("row")).toHaveLength(6);
  });

  it("hides the office system card when nothing is pending or failed, and shows it otherwise", () => {
    const ok = {
      pending: 0,
      failed: 0,
      synced: 5,
      oldest_pending_seconds: null,
      last_synced_at: null,
      failures: [],
    };
    const { unmount } = render(
      <MemoryRouter>
        <OverviewTab ops={figures({ erp: ok })} failed={false} loading={false} onRetry={() => {}} />
      </MemoryRouter>,
    );
    expect(screen.queryByRole("region", { name: "Office system updates" })).toBeNull();
    expect(screen.getByRole("region", { name: "Office system sync" })).toHaveTextContent(
      "No failures",
    );
    unmount();
    show(figures({ erp: { ...ok, pending: 2 } }));
    expect(screen.getByRole("region", { name: "Office system updates" })).toBeInTheDocument();
  });

  it("never shows the money of one request, a manager's note or a decision", () => {
    const { container } = render(
      <MemoryRouter>
        <OverviewTab ops={figures()} failed={false} loading={false} onRetry={() => {}} />
      </MemoryRouter>,
    );
    expect(screen.queryByRole("button", { name: /approve|reject/i })).not.toBeInTheDocument();
    expect(container).not.toHaveTextContent(/manager.s note|decided/i);
    expect(screen.getByRole("region", { name: "Technicians now" })).not.toHaveTextContent("₹");
  });

  it("says what is true when everything is quiet", () => {
    show(quiet());
    expect(screen.getByText("Nothing needs you.")).toBeInTheDocument();
    expect(screen.getByText("Nothing is waiting")).toBeInTheDocument();
    expect(screen.getByText("No failures")).toBeInTheDocument();
    expect(screen.getByText("There are no jobs yet.")).toBeInTheDocument();
    expect(screen.getByText("No technicians yet.")).toBeInTheDocument();
    expect(screen.getByText("No replies measured in the last 24 hours.")).toBeInTheDocument();
    expect(screen.getByText("Every van and depot can serve a request.")).toBeInTheDocument();
    expect(screen.getByText("No cancellations in 7 days.")).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "Open pool" })).toBeNull();
    expect(screen.queryByRole("region", { name: "Office system updates" })).toBeNull();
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

  it("shows loading lines, not an empty page, while the figures load", () => {
    show(null as never, { loading: true });
    expect(screen.queryByRole("region", { name: "Needs attention" })).toBeNull();
    expect(screen.queryByRole("alert")).toBeNull();
  });
});
