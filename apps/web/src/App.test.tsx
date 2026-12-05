import { act, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import { job } from "./test/fakes";
import { App } from "./App";

const techUser = {
  id: "T-17",
  org_id: "ORG-DEFAULT",
  email: "ravi@coolserv.demo",
  name: "Ravi",
  phone: null,
  role: "technician" as const,
  status: "active" as const,
  language: "hi-en",
  van_warehouse_id: "V-17",
  depot_warehouse_id: "DEPOT-MADHAPUR",
  default_tech_cap_paise: 300000,
  employee_code: "EMP-17",
  territory: "Madhapur",
  approval_limit_paise: null,
  region: null,
  notify_email: null,
};

const opsUser = {
  ...techUser,
  id: "O-01",
  email: "ops@coolserv.demo",
  name: "Ops Desk",
  role: "ops" as const,
  language: "en",
  van_warehouse_id: null,
};

afterEach(() => localStorage.clear());

describe("App", () => {
  it("shows a retryable startup error instead of waiting forever after a network failure", async () => {
    let offline = true;
    vi.stubGlobal(
      "fetch",
      vi.fn((url: string) => {
        if (url === "/v1/auth/config") {
          if (offline) return Promise.reject(new TypeError("network"));
          return Promise.resolve(
            new Response(JSON.stringify({ google_client_id: null, demo_login_enabled: false })),
          );
        }
        return Promise.resolve(
          new Response(JSON.stringify({ detail: "No cookie" }), { status: 401 }),
        );
      }),
    );
    render(
      <MemoryRouter>
        <App />
      </MemoryRouter>,
    );
    expect(await screen.findByRole("alert")).toHaveTextContent("Could not connect");
    offline = false;
    await userEvent.click(screen.getByRole("button", { name: "TRY AGAIN" }));
    expect(await screen.findByText("Sign in to FieldSure")).toBeInTheDocument();
  });
  it("shows login screen when no refresh session exists and supports demo sign-in", async () => {
    let finishLogout!: (response: Response) => void;
    vi.stubGlobal(
      "fetch",
      vi.fn((url: string) => {
        if (url === "/v1/auth/config") {
          return Promise.resolve(
            new Response(JSON.stringify({ google_client_id: null, demo_login_enabled: true }), {
              status: 200,
            }),
          );
        }
        if (url === "/v1/auth/refresh") {
          return Promise.resolve(
            new Response(JSON.stringify({ detail: "No cookie" }), { status: 401 }),
          );
        }
        if (url === "/v1/auth/demo") {
          return Promise.resolve(
            new Response(
              JSON.stringify({
                access_token: "tok-tech",
                token_type: "bearer",
                expires_in: 900,
                user: techUser,
              }),
              { status: 200 },
            ),
          );
        }
        if (url === "/v1/auth/logout")
          return new Promise<Response>((done) => (finishLogout = done));
        if (url === "/v1/events") return new Promise(() => {});
        if (url === "/v1/jobs") {
          return Promise.resolve(
            new Response(
              JSON.stringify([job({ client_name: "Sunrise Hospital", draft_id: null })]),
              {
                status: 200,
              },
            ),
          );
        }
        return Promise.resolve(new Response(JSON.stringify({}), { status: 200 }));
      }),
    );

    render(
      <MemoryRouter initialEntries={["/manager"]}>
        <App />
      </MemoryRouter>,
    );

    localStorage.setItem("fieldsure.firstRun.T-17", "1");
    await screen.findByText(/Sign in to FieldSure/);
    // Demo people are folded away and named by first name only, with no ids or language codes.
    expect(screen.getByText("Demo people").closest("details")).not.toBeNull();
    expect(screen.queryByText(/T-17|hi-en|te-en/)).not.toBeInTheDocument();
    await userEvent.click(screen.getByRole("radio", { name: /Ravi/ }));
    await userEvent.click(screen.getByRole("button", { name: "Continue as Ravi" }));
    await screen.findAllByText(/Sunrise Hospital/);

    // Role isolation: the technician has no screen switcher and no way to /manager or /ops, and
    // sees the technician home in their own language.
    expect(screen.queryByRole("navigation", { name: "Screens" })).not.toBeInTheDocument();
    expect(screen.queryByRole("link")).not.toBeInTheDocument();
    expect(screen.getByText("नमस्ते Ravi")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: /प्रोफ़ाइल: Ravi/ }));
    await userEvent.click(screen.getByRole("menuitem", { name: "साइन आउट" }));
    expect(screen.queryByText("नमस्ते Ravi")).not.toBeInTheDocument();
    expect(screen.queryByText("Sign in to FieldSure")).not.toBeInTheDocument();
    await act(async () => finishLogout(new Response(JSON.stringify({ ok: true }))));
    expect(await screen.findByText("Sign in to FieldSure")).toBeInTheDocument();
  });

  it("restores ops session on reload and isolates ops from manager screen", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn((url: string) => {
        if (url === "/v1/auth/config") {
          return Promise.resolve(
            new Response(
              JSON.stringify({ google_client_id: "client-123", demo_login_enabled: false }),
              { status: 200 },
            ),
          );
        }
        if (url === "/v1/auth/refresh") {
          return Promise.resolve(
            new Response(
              JSON.stringify({
                access_token: "tok-ops",
                token_type: "bearer",
                expires_in: 900,
                user: opsUser,
              }),
              { status: 200 },
            ),
          );
        }
        if (url === "/v1/events") return new Promise(() => {});
        if (url === "/v1/jobs") return Promise.resolve(new Response("[]", { status: 200 }));
        if (url === "/v1/admin/users") {
          return Promise.resolve(
            new Response(JSON.stringify({ users: [techUser, opsUser], warehouses: [] }), {
              status: 200,
            }),
          );
        }
        return Promise.resolve(new Response(JSON.stringify({}), { status: 200 }));
      }),
    );

    render(
      <MemoryRouter initialEntries={["/manager"]}>
        <App />
      </MemoryRouter>,
    );

    await userEvent.click(
      within(await screen.findByRole("navigation", { name: "Screens" })).getByRole("link", {
        name: "People",
      }),
    );
    await screen.findByRole("heading", { level: 1, name: "People" });
    const nav = screen.getByRole("navigation", { name: "Screens" });
    expect([...nav.querySelectorAll("a")].map((a) => a.getAttribute("href"))).toEqual([
      "/ops",
      "/ops/jobs",
      "/ops/people",
      "/ops/insights",
      "/ops/activity",
    ]);
  });

  it("sets the page language from the signed-in user's profile", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn((url: string) => {
        if (url === "/v1/auth/config")
          return Promise.resolve(
            new Response(JSON.stringify({ google_client_id: null, demo_login_enabled: false })),
          );
        if (url === "/v1/auth/refresh")
          return Promise.resolve(
            new Response(
              JSON.stringify({
                access_token: "t",
                token_type: "bearer",
                expires_in: 900,
                user: techUser,
              }),
            ),
          );
        if (url === "/v1/events") return new Promise(() => {});
        if (url === "/v1/jobs") return Promise.resolve(new Response("[]"));
        return Promise.resolve(new Response("{}"));
      }),
    );
    render(
      <MemoryRouter initialEntries={["/tech"]}>
        <App />
      </MemoryRouter>,
    );
    await screen.findByText("नमस्ते Ravi");
    await waitFor(() => expect(document.documentElement.lang).toBe("hi"));
  });
});
