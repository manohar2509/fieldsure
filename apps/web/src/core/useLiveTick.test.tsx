import { act, render } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { fakes, renderWith } from "../test/fakes";
import { RESYNC_MS, useLiveTick } from "./useLiveTick";

function Probe({ onTick }: { onTick(tick: number): void }) {
  const { tick } = useLiveTick();
  onTick(tick);
  return null;
}

afterEach(() => vi.useRealTimers());

describe("useLiveTick", () => {
  it("goes up on an event, on a resync and on the timer, so a lost event cannot leave old figures", () => {
    vi.useFakeTimers();
    const fake = fakes();
    const seen: number[] = [];
    renderWith(fake, <Probe onTick={(t) => seen.push(t)} />);
    const last = () => seen[seen.length - 1];
    expect(last()).toBe(0);
    fake.emit({ event: "draft.patched", work_order_id: "WO-1" } as never);
    expect(last()).toBe(1);
    fake.emit({ event: "latency.sample" } as never);
    expect(last()).toBe(1);
    fake.resync();
    expect(last()).toBe(2);
    act(() => void vi.advanceTimersByTime(RESYNC_MS));
    expect(last()).toBe(3);
  });

  it("does not poll while the tab is hidden, and loads again when it shows", () => {
    vi.useFakeTimers();
    const seen: number[] = [];
    const view = render(<Probe onTick={(t) => seen.push(t)} />);
    const state = vi.spyOn(document, "visibilityState", "get").mockReturnValue("hidden");
    act(() => void vi.advanceTimersByTime(RESYNC_MS));
    expect(seen[seen.length - 1]).toBe(0);
    state.mockReturnValue("visible");
    act(() => void document.dispatchEvent(new Event("visibilitychange")));
    expect(seen[seen.length - 1]).toBe(1);
    view.unmount();
  });
});
