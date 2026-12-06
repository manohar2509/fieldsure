import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import { App } from "../App";
import { fakes, renderWith } from "../test/fakes";
import { ReportPrint } from "./ReportPrint";

afterEach(() => vi.unstubAllGlobals());

describe("ReportPrint", () => {
  it("loads the staff report and offers print", async () => {
    const fake = fakes();
    renderWith(fake, <ReportPrint />, "/report/WO-4412");
    expect(await screen.findByRole("button", { name: "Print or save as PDF" })).toBeEnabled();
    expect(fake.api.getReport).toHaveBeenCalled();
  });

  it("says so when the report cannot be read", async () => {
    const fake = fakes();
    fake.api.getReport!.mockRejectedValue(new Error("no"));
    renderWith(fake, <ReportPrint />);
    expect(await screen.findByRole("alert")).toHaveTextContent("Could not load the report");
  });
});

describe("the customer link route", () => {
  it("opens with no sign-in and never asks the session endpoints", async () => {
    const fetchFn = vi.fn().mockResolvedValue(new Response("{}", { status: 404 }));
    vi.stubGlobal("fetch", fetchFn);
    render(
      <MemoryRouter initialEntries={["/r/abc"]}>
        <App />
      </MemoryRouter>,
    );
    expect(await screen.findByRole("alert")).toHaveTextContent("not valid");
    const urls = fetchFn.mock.calls.map((c) => String(c[0]));
    expect(urls).toEqual(["/v1/public/reports/abc"]);
  });
});
