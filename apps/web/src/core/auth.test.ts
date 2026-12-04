import { afterEach, describe, expect, it, vi } from "vitest";
import { logoutSession, refreshSession } from "./auth";

afterEach(() => vi.useRealTimers());

describe("refresh cookie lifecycle", () => {
  it("shares an in-flight refresh and drains it before sending logout", async () => {
    let deliver!: (response: Response) => void;
    const fetcher = vi
      .fn<typeof fetch>()
      .mockImplementation((path) =>
        path === "/v1/auth/refresh"
          ? new Promise<Response>((done) => (deliver = done))
          : Promise.resolve(new Response(JSON.stringify({ ok: true }))),
      );
    const first = refreshSession(fetcher);
    const second = refreshSession(fetcher);
    expect(second).toBe(first);
    const logout = logoutSession(fetcher);
    expect(fetcher).toHaveBeenCalledTimes(1);
    deliver(new Response(JSON.stringify({ access_token: "rotated" })));
    await first;
    await logout;
    expect(fetcher.mock.calls.map(([path]) => path)).toEqual([
      "/v1/auth/refresh",
      "/v1/auth/logout",
    ]);
  });

  it("aborts a hung refresh before logout, so a late cookie response cannot overtake it", async () => {
    vi.useFakeTimers();
    const fetcher = vi.fn<typeof fetch>().mockImplementation((path, init) => {
      if (path === "/v1/auth/logout") return Promise.resolve(new Response('{"ok":true}'));
      return new Promise((_, reject) => {
        init?.signal?.addEventListener("abort", () =>
          reject(new DOMException("aborted", "AbortError")),
        );
      });
    });
    const refresh = refreshSession(fetcher).catch(() => null);
    const logout = logoutSession(fetcher);
    await vi.advanceTimersByTimeAsync(10_000);
    expect(await refresh).toBeNull();
    expect(await logout).toEqual({ ok: true });
    expect(fetcher).toHaveBeenCalledTimes(2);
  });
});
