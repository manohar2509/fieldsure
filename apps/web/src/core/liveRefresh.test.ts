import { describe, expect, it } from "vitest";
import { shouldReload } from "./liveRefresh";

describe("shouldReload", () => {
  it("reloads for a draft or commit event", () => {
    expect(shouldReload({ event: "draft.patched" })).toBe(true);
    expect(shouldReload({ event: "commit.done" })).toBe(true);
  });

  it("does not reload for the sample events", () => {
    expect(shouldReload({ event: "latency.sample" })).toBe(false);
    expect(shouldReload({ event: "cost.sample" })).toBe(false);
  });
});
