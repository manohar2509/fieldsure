import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";
import { opsDashboard } from "../../test/fakes";
import { InsightsTab } from "./InsightsTab";

const figures = (over = {}) => opsDashboard(over).ops!;

const show = (ops = figures(), props: { failed?: boolean; loading?: boolean } = {}) => {
  const onRetry = vi.fn();
  render(
    <MemoryRouter>
      <InsightsTab ops={ops} failed={false} loading={false} onRetry={onRetry} {...props} />
    </MemoryRouter>,
  );
  return onRetry;
};

const card = (name: string) => screen.getByRole("region", { name });

const stockRow = (i: number) => ({
  warehouse_id: `V-${i}`,
  warehouse_name: `Van ${i}`,
  part_id: `PT-${i}`,
  part_name: `Part ${i}`,
  unit: "pc" as const,
  on_hand: 1,
  reserved: 0,
  available: 1,
  max_qty: 4,
  status: "low" as const,
});

describe("Insights tab", () => {
  it("gives every card its window and a sentence", () => {
    show();
    const windows: [string, string][] = [
      ["Manager wait", "Now"],
      ["Office system", "All time"],
      ["Voice", "24 hours"],
      ["Stock", "Now"],
      ["Authorised value", "30 days"],
      ["Repeat repairs", "90 days"],
      ["Cancellations", "7 days"],
      ["Team", "Now and 7 days"],
    ];
    for (const [name, window] of windows) {
      expect(within(card(name)).getByText(window)).toBeInTheDocument();
      expect(card(name).querySelector("figcaption")?.textContent).toBeTruthy();
    }
  });

  it("says the point of each chart in the server's numbers", () => {
    show();
    expect(card("Manager wait")).toHaveTextContent(
      "4 requests are waiting, 0 for over 15 minutes.",
    );
    expect(card("Office system")).toHaveTextContent(
      "1 failed and 2 pending, the oldest pending 3 min.",
    );
    expect(card("Voice")).toHaveTextContent("Replies take about 2.0 s, 9 in 10 under 2.4 s.");
    expect(card("Stock")).toHaveTextContent("1 part is out.");
    expect(card("Repeat repairs")).toHaveTextContent("replaced more than once on one unit");
  });

  it("shows the failed update with its reason, and the stock gauge as the word Out", () => {
    show();
    expect(
      within(card("Office system")).getByText("Simulated 503 from the office system"),
    ).toBeInTheDocument();
    expect(within(card("Stock")).getAllByText("Out").length).toBeGreaterThan(0);
  });

  it("gives every chart the same numbers as a table for a screen reader", () => {
    show();
    const table = within(card("Manager wait")).getByRole("table", { hidden: true });
    expect(within(table).getAllByRole("row", { hidden: true })).toHaveLength(4);
    expect(table).toHaveTextContent("Under 5 min1");
  });

  it("never draws the per-visit limit as a bar, only writes it beside the client", () => {
    show(
      figures({
        value_by_client_30d: [
          {
            client_id: "C-1",
            client_name: "Lakeview Mall",
            jobs: 4,
            authorised_paise: 560000,
            visit_cap_paise: 500000,
          },
        ],
      }),
    );
    const value = card("Authorised value");
    expect(value).toHaveTextContent("Limit per visit ₹5,000");
    expect(value).toHaveTextContent("The limit is per visit, not per month.");
    expect(value.querySelectorAll(".hbar-track")).toHaveLength(1);
  });

  it("caps the stock list at six and shows the rest on request", async () => {
    show(figures({ stock_risk: Array.from({ length: 8 }, (_, i) => stockRow(i)) }));
    const stock = card("Stock");
    expect(stock.querySelectorAll(".hbars li")).toHaveLength(6);
    await userEvent.click(within(stock).getByRole("button", { name: "Show all 8" }));
    expect(stock.querySelectorAll(".hbars li")).toHaveLength(8);
    await userEvent.click(within(stock).getByRole("button", { name: "Show fewer" }));
    expect(stock.querySelectorAll(".hbars li")).toHaveLength(6);
  });

  it("says what is true, and draws nothing, when the figures are empty", () => {
    show(
      figures({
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
        stock_risk: [],
        repeats: [],
        cancellations_7d: { count: 0, released_paise: 0, credit_notes: 0, credit_note_paise: 0 },
        value_by_client_30d: [],
      }),
    );
    expect(card("Manager wait")).toHaveTextContent("Nothing is waiting for a manager.");
    expect(card("Office system")).toHaveTextContent("All 5 updates reached the office system.");
    expect(card("Voice")).toHaveTextContent("No replies were measured in the last 24 hours.");
    expect(card("Voice").querySelector(".range")).toBeNull();
    expect(card("Stock")).toHaveTextContent("Every van and depot can serve a request.");
    expect(card("Repeat repairs")).toHaveTextContent("No part was replaced twice on one unit.");
    expect(card("Cancellations")).toHaveTextContent("No cancellations in 7 days.");
    expect(card("Authorised value")).toHaveTextContent("Nothing was authorised in 30 days.");
  });

  it("shows 'Not available' with a retry when the figures could not be loaded", async () => {
    const onRetry = show(null as never, { failed: true });
    expect(screen.getByRole("alert")).toHaveTextContent("Not available");
    await userEvent.click(screen.getByRole("button", { name: "Try again" }));
    expect(onRetry).toHaveBeenCalled();
  });

  it("shows loading lines while the figures load", () => {
    show(null as never, { loading: true });
    expect(screen.queryByRole("region", { name: "Voice" })).toBeNull();
    expect(screen.queryByRole("alert")).toBeNull();
  });
});
