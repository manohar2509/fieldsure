import { act, renderHook } from "@testing-library/react";
import type { ReactNode } from "react";
import { expect, it, vi } from "vitest";
import { useCoreEvents } from "./hooks";
import { ServicesProvider, type Services } from "./services";
import { fakes } from "./test/fakes";

it("resyncs the retained job once a replacement authenticated stream opens", () => {
  const first = fakes();
  const next = fakes();
  let services: Services = first.services;
  const recovered = vi.fn();
  const view = renderHook(() => useCoreEvents({ onResync: recovered }), {
    wrapper: ({ children }: { children: ReactNode }) => (
      <ServicesProvider value={services}>{children}</ServicesProvider>
    ),
  });
  expect(recovered).not.toHaveBeenCalled();
  services = next.services;
  act(() => view.rerender());
  expect(recovered).toHaveBeenCalledOnce();
});
