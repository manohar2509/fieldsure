import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it } from "vitest";
import { App } from "./App";

describe("App", () => {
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
