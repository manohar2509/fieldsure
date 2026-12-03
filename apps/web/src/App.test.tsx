import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { job } from "./test/fakes";
import { App } from "./App";

describe("App", () => {
  it("discards the previous identity's job data when the token changes", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn((url: string, options: RequestInit) => {
        if (url === "/v1/events") return new Promise(() => {});
        const auth = (options.headers as Record<string, string>).Authorization;
        return Promise.resolve(
          new Response(
            JSON.stringify([
              job({
                client_name: auth === "Bearer first" ? "First client" : "Second client",
                draft_id: null,
              }),
            ]),
            { status: 200 },
          ),
        );
      }),
    );
    render(
      <MemoryRouter initialEntries={["/tech"]}>
        <App />
      </MemoryRouter>,
    );
    await userEvent.type(screen.getByLabelText(/Dev token/), "first");
    await userEvent.click(screen.getByRole("button", { name: "Use token" }));
    await screen.findAllByText(/First client/);
    await userEvent.type(screen.getByLabelText(/Dev token/), "second");
    await userEvent.click(screen.getByRole("button", { name: "Use token" }));
    await screen.findAllByText(/Second client/);
    expect(screen.queryByText(/First client/)).not.toBeInTheDocument();
  });
  it("asks for a dev token before loading anything", () => {
    render(
      <MemoryRouter initialEntries={["/ops"]}>
        <App />
      </MemoryRouter>,
    );
    expect(screen.getByText(/Paste a dev token above/)).toBeInTheDocument();
    expect(screen.getByLabelText(/Dev token/)).toHaveAttribute("type", "password");
  });

  it("links the three screens and sends the root to the technician screen", () => {
    render(
      <MemoryRouter initialEntries={["/"]}>
        <App />
      </MemoryRouter>,
    );
    const nav = screen.getByRole("navigation", { name: "Screens" });
    expect([...nav.querySelectorAll("a")].map((a) => a.getAttribute("href"))).toEqual([
      "/tech",
      "/manager",
      "/ops",
    ]);
    expect(screen.getByRole("link", { name: "Technician" })).toHaveAttribute(
      "aria-current",
      "page",
    );
  });
});
