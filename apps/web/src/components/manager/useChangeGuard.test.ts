import { act, renderHook } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { useChangeGuard } from "./useChangeGuard";

beforeEach(() => vi.useFakeTimers());
afterEach(() => vi.useRealTimers());

describe("useChangeGuard", () => {
  it("does not guard the first request shown", () => {
    const { result } = renderHook(({ key }) => useChangeGuard(key), {
      initialProps: { key: "a:1" as string | null },
    });
    expect(result.current).toBe(false);
  });

  it("guards for one second after the request changes, then lets go", () => {
    const { result, rerender } = renderHook(({ key }) => useChangeGuard(key), {
      initialProps: { key: "a:1" as string | null },
    });
    rerender({ key: "a:2" });
    expect(result.current).toBe(true);
    act(() => void vi.advanceTimersByTime(999));
    expect(result.current).toBe(true);
    act(() => void vi.advanceTimersByTime(2));
    expect(result.current).toBe(false);
  });

  it("does not guard when nothing is shown, or when a request opens after nothing was shown", () => {
    const { result, rerender } = renderHook(({ key }) => useChangeGuard(key), {
      initialProps: { key: "a:1" as string | null },
    });
    rerender({ key: null });
    expect(result.current).toBe(false);
    rerender({ key: "b:1" });
    expect(result.current).toBe(false);
  });
});
