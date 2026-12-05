import { describe, expect, it } from "vitest";
import { opsDashboard } from "../test/fakes";
import {
  cancelSentence,
  erpSentence,
  share,
  stockSentence,
  teamSentence,
  valueSentence,
  voiceSentence,
  waitingSentence,
} from "./insights";

const ops = () => opsDashboard().ops!;

describe("share", () => {
  it("is a width between 0 and 100", () => {
    expect(share(1, 4)).toBe(25);
    expect(share(9, 4)).toBe(100);
  });
  it("is 0 for nothing, a missing whole or bad input", () => {
    expect(share(0, 4)).toBe(0);
    expect(share(3, 0)).toBe(0);
    expect(share(-1, 4)).toBe(0);
    expect(share(Number.NaN, 4)).toBe(0);
  });
});

describe("sentences", () => {
  it("says all requests are late only when every one is", () => {
    const bands = { under_5_min: 0, from_5_to_15_min: 0, over_15_min: 5 };
    expect(
      waitingSentence({ count: 5, oldest_seconds: 2000, bands, value_paise: 0 } as never),
    ).toBe("All 5 requests have waited over 15 minutes.");
    expect(
      waitingSentence({
        count: 5,
        oldest_seconds: 2000,
        bands: { ...bands, under_5_min: 2, over_15_min: 3 },
        value_paise: 0,
      } as never),
    ).toBe("5 requests are waiting, 3 for over 15 minutes.");
  });

  it("names failed and pending updates, and is calm when there are none", () => {
    expect(erpSentence({ ...ops().erp, failed: 0, pending: 0, synced: 7 })).toBe(
      "All 7 updates reached the office system.",
    );
    expect(erpSentence({ ...ops().erp, failed: 2, pending: 0 })).toBe("2 failed.");
  });

  it("reads a missing reply time as no replies, not zero", () => {
    expect(
      voiceSentence({
        ...ops().voice,
        reply_latency_24h: { samples: 0, p50_ms: null, p90_ms: null },
      }),
    ).toBe("No replies were measured in the last 24 hours.");
    expect(voiceSentence(ops().voice)).toBe("Replies take about 2.0 s, 9 in 10 under 2.4 s.");
  });

  it("counts stock that is out and stock that is low", () => {
    const row = ops().stock_risk[0]!;
    expect(stockSentence([row, { ...row, status: "low" }, { ...row, status: "low" }])).toBe(
      "1 part is out, 2 more are below what one repair may take.",
    );
    expect(stockSentence([{ ...row, status: "low" }])).toBe(
      "1 part is below what one repair may take.",
    );
  });

  it("adds up the authorised value and the jobs without computing any money of its own", () => {
    expect(
      valueSentence([
        {
          client_id: "a",
          client_name: "A",
          jobs: 2,
          authorised_paise: 100000,
          visit_cap_paise: 500000,
        },
        {
          client_id: "b",
          client_name: "B",
          jobs: 1,
          authorised_paise: 50000,
          visit_cap_paise: 500000,
        },
      ]),
    ).toBe("₹1,500 authorised across 3 jobs.");
  });

  it("states cancellations and team sign-ins", () => {
    expect(
      cancelSentence({ count: 3, released_paise: 440000, credit_notes: 1, credit_note_paise: 0 }),
    ).toBe("3 cancelled, ₹4,400 released.");
    expect(
      teamSentence({
        active: 9,
        invited: 1,
        disabled: 2,
        never_signed_in: 2,
        signed_in_7d: 7,
        last_sign_in_at: null,
      }),
    ).toBe("7 of 9 active people signed in this week, 2 never signed in.");
  });
});
