import { render, screen } from "@testing-library/react";
import { useEffect } from "react";
import { expect, it, vi } from "vitest";
import { ServicesFromToken } from "./services";

it("retains mounted job state on token refresh and clears it on identity change", () => {
  const mounted = vi.fn();
  const stopped = vi.fn();
  function Job() {
    useEffect(() => {
      mounted();
      return stopped;
    }, []);
    return <p>current job</p>;
  }
  const view = render(
    <ServicesFromToken token="old" identity="org:tech">
      <Job />
    </ServicesFromToken>,
  );
  view.rerender(
    <ServicesFromToken token="new" identity="org:tech">
      <Job />
    </ServicesFromToken>,
  );
  expect(mounted).toHaveBeenCalledTimes(1);
  expect(stopped).not.toHaveBeenCalled();
  expect(screen.getByText("current job")).toBeInTheDocument();
  view.rerender(
    <ServicesFromToken token="other" identity="org:other">
      <Job />
    </ServicesFromToken>,
  );
  expect(stopped).toHaveBeenCalledTimes(1);
  expect(mounted).toHaveBeenCalledTimes(2);
});
