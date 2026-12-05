import { act, renderHook, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { describe, expect, it } from "vitest";
import type { DraftView } from "./core/api";
import { useDraft, useResource } from "./hooks";
import { ServicesProvider } from "./services";
import { draft, fakes } from "./test/fakes";

interface Deferred<T> {
  promise: Promise<T>;
  resolve(value: T): void;
  reject(error: unknown): void;
}

function defer<T>(): Deferred<T> {
  let resolve!: (value: T) => void;
  let reject!: (error: unknown) => void;
  const promise = new Promise<T>((res, rej) => {
    resolve = res;
    reject = rej;
  });
  return { promise, resolve, reject };
}

describe("useResource under a burst of reload requests", () => {
  it("keeps showing finished loads while newer ticks keep arriving", async () => {
    const pending: Deferred<number>[] = [];
    const load = () => {
      const d = defer<number>();
      pending.push(d);
      return d.promise;
    };
    const view = renderHook(({ tick }) => useResource("k", load, tick), {
      initialProps: { tick: 0 },
    });
    // Ticks arrive faster than the server answers. The old code threw each answer away.
    for (let tick = 1; tick <= 4; tick += 1) {
      view.rerender({ tick });
    }
    await act(async () => {
      pending[0]!.resolve(10);
      await Promise.resolve();
    });
    await waitFor(() => expect(view.result.current.data).toBe(10));
    // The ticks that arrived meanwhile collapse into one more load.
    await waitFor(() => expect(pending).toHaveLength(2));
    await act(async () => {
      pending[1]!.resolve(20);
      await Promise.resolve();
    });
    await waitFor(() => expect(view.result.current.data).toBe(20));
    expect(pending).toHaveLength(2);
  });

  it("runs one load at a time, so an older answer can never land after a newer one", async () => {
    const pending: Deferred<number>[] = [];
    const load = () => {
      const d = defer<number>();
      pending.push(d);
      return d.promise;
    };
    const view = renderHook(({ tick }) => useResource("k", load, tick), {
      initialProps: { tick: 0 },
    });
    view.rerender({ tick: 1 });
    expect(pending).toHaveLength(1);
    await act(async () => {
      pending[0]!.resolve(1);
      await Promise.resolve();
    });
    await waitFor(() => expect(pending).toHaveLength(2));
    await act(async () => {
      pending[1]!.resolve(2);
      await Promise.resolve();
    });
    await waitFor(() => expect(view.result.current.data).toBe(2));
  });

  it("fences a previous visit when returning to the same key", async () => {
    const pending = [defer<string>(), defer<string>(), defer<string>()];
    let count = 0;
    const view = renderHook(({ key }) => useResource(key, () => pending[count++]!.promise, 0), {
      initialProps: { key: "a" },
    });
    view.rerender({ key: "b" });
    view.rerender({ key: "a" });
    await act(async () => {
      pending[2]!.resolve("new A");
    });
    expect(view.result.current.data).toBe("new A");
    await act(async () => {
      pending[0]!.resolve("old A");
      pending[1]!.resolve("B");
    });
    expect(view.result.current.data).toBe("new A");
  });

  it("drops an answer for another key", async () => {
    const first = defer<string>();
    const second = defer<string>();
    const answers: Record<string, Deferred<string>> = { a: first, b: second };
    const view = renderHook(({ key }) => useResource(key, () => answers[key]!.promise, 0), {
      initialProps: { key: "a" },
    });
    view.rerender({ key: "b" });
    await act(async () => {
      second.resolve("B");
      first.resolve("A");
      await Promise.resolve();
    });
    await waitFor(() => expect(view.result.current.data).toBe("B"));
  });
});

describe("useDraft never goes back to an older version", () => {
  const wrapper = (fake: ReturnType<typeof fakes>) =>
    function Wrap({ children }: { children: ReactNode }) {
      return <ServicesProvider value={fake.services}>{children}</ServicesProvider>;
    };

  it("ignores an older version of the same draft that arrives later", async () => {
    const fake = fakes();
    const second = draft({ version: 3, phase: "APPROVED" });
    fake.api.getDraft.mockResolvedValueOnce(second);
    const view = renderHook(({ tick }) => useDraft("D-1", tick), {
      wrapper: wrapper(fake),
      initialProps: { tick: 0 },
    });
    await waitFor(() => expect(view.result.current.data?.version).toBe(3));
    fake.api.getDraft.mockResolvedValueOnce(draft({ version: 2, phase: "AWAITING_APPROVAL" }));
    view.rerender({ tick: 1 });
    await waitFor(() => expect(fake.api.getDraft).toHaveBeenCalledTimes(2));
    await act(async () => {
      await Promise.resolve();
    });
    expect(view.result.current.data?.version).toBe(3);
    expect(view.result.current.data?.phase).toBe("APPROVED");
  });

  it("accepts the same version with a new phase (an approval does not bump the version)", async () => {
    const fake = fakes();
    fake.api.getDraft.mockResolvedValueOnce(draft({ phase: "AWAITING_APPROVAL" }));
    const view = renderHook(({ tick }) => useDraft("D-1", tick), {
      wrapper: wrapper(fake),
      initialProps: { tick: 0 },
    });
    await waitFor(() => expect(view.result.current.data?.phase).toBe("AWAITING_APPROVAL"));
    fake.api.getDraft.mockResolvedValueOnce(draft({ phase: "APPROVED" }));
    view.rerender({ tick: 1 });
    await waitFor(() => expect(view.result.current.data?.phase).toBe("APPROVED"));
  });

  it("shows the last known draft at once when the screen is entered again", async () => {
    const fake = fakes();
    const slow = defer<DraftView>();
    fake.api.getDraft.mockResolvedValueOnce(draft({ version: 3, phase: "APPROVED" }));
    const first = renderHook(() => useDraft("D-1", 0), { wrapper: wrapper(fake) });
    await waitFor(() => expect(first.result.current.data?.phase).toBe("APPROVED"));
    first.unmount();
    fake.api.getDraft.mockReturnValueOnce(slow.promise);
    const again = renderHook(() => useDraft("D-1", 0), { wrapper: wrapper(fake) });
    // Entered again: the earlier answer is on screen while the new one is on its way.
    expect(again.result.current.data?.phase).toBe("APPROVED");
  });
});
