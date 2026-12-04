import { act, renderHook } from "@testing-library/react";
import { useState } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { AuthRequestError, type AuthSession } from "./auth";
import { useSessionRefresh } from "./useSessionRefresh";
import * as auth from "./auth";

const original = {
  access_token: "old",
  expires_in: 120,
  user: { id: "T-17", org_id: "ORG-DEFAULT", role: "technician", language: "en", phone: null },
} as AuthSession;
function useFixture() {
  const [session, setSession] = useState<AuthSession | null>(original);
  const retrying = useSessionRefresh(session, setSession);
  return { session, setSession, retrying };
}

beforeEach(() => vi.useFakeTimers());
afterEach(() => vi.useRealTimers());

describe("access session renewal", () => {
  it("renews one minute before expiry and preserves a preference saved during the request", async () => {
    let resolve!: (session: AuthSession) => void;
    const refresh = vi
      .spyOn(auth, "refreshSession")
      .mockImplementation(() => new Promise((done) => (resolve = done)));
    const { result } = renderHook(useFixture);
    await act(() => vi.advanceTimersByTimeAsync(59_999));
    expect(refresh).not.toHaveBeenCalled();
    await act(() => vi.advanceTimersByTimeAsync(1));
    expect(refresh).toHaveBeenCalledOnce();
    act(() =>
      result.current.setSession({ ...original, user: { ...original.user, language: "te-en" } }),
    );
    act(() =>
      result.current.setSession({ ...original, user: { ...original.user, language: "en" } }),
    );
    await act(async () =>
      resolve({ ...original, access_token: "new", user: { ...original.user, language: "te-en" } }),
    );
    expect(result.current.session?.access_token).toBe("new");
    expect(result.current.session?.user.language).toBe("en");
  });

  it("does not restore a signed-out account from a late refresh", async () => {
    let resolve!: (session: AuthSession) => void;
    vi.spyOn(auth, "refreshSession").mockImplementation(
      () => new Promise((done) => (resolve = done)),
    );
    const { result } = renderHook(useFixture);
    await act(() => vi.advanceTimersByTimeAsync(60_000));
    act(() => result.current.setSession(null));
    await act(async () => resolve({ ...original, access_token: "late" }));
    expect(result.current.session).toBeNull();
  });

  it("retries network failures and ends a revoked session", async () => {
    const refresh = vi
      .spyOn(auth, "refreshSession")
      .mockRejectedValueOnce(new TypeError("network"))
      .mockRejectedValueOnce(new AuthRequestError("revoked", 401));
    const { result } = renderHook(useFixture);
    await act(() => vi.advanceTimersByTimeAsync(60_000));
    expect(result.current.retrying).toBe(true);
    expect(result.current.session).not.toBeNull();
    await act(() => vi.advanceTimersByTimeAsync(10_000));
    expect(refresh).toHaveBeenCalledTimes(2);
    expect(result.current.session).toBeNull();
  });

  it("does not silently switch to another identity returned by a shared refresh cookie", async () => {
    vi.spyOn(auth, "refreshSession").mockResolvedValue({
      ...original,
      access_token: "other",
      user: { ...original.user, id: "T-99" },
    });
    const { result } = renderHook(useFixture);
    await act(() => vi.advanceTimersByTimeAsync(60_000));
    expect(result.current.session).toBeNull();
  });
});
