import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, useLocation } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import { App } from "./App";
import { createApi, ApiError } from "./core/api";
import type { UserAccount } from "./core/auth";
import { approval, managerDashboard, opsDashboard } from "./test/fakes";

const person = (over: Partial<UserAccount>): UserAccount => ({
  id: "T-17",
  org_id: "ORG-DEFAULT",
  email: "x@coolserv.demo",
  name: "Ravi",
  phone: null,
  role: "technician",
  status: "active",
  language: "en",
  van_warehouse_id: null,
  depot_warehouse_id: null,
  default_tech_cap_paise: 300000,
  employee_code: null,
  territory: null,
  approval_limit_paise: null,
  region: null,
  notify_email: null,
  ...over,
});

const PEOPLE = {
  technician: person({}),
  manager: person({ id: "M-03", name: "Priya", role: "manager" }),
  ops: person({ id: "O-01", name: "Ops Desk", role: "ops" }),
};

function Where() {
  return <p data-testid="where">{useLocation().pathname}</p>;
}

// A server that signs in as `role` and answers each route the way Core does for that role.
function serve(role: keyof typeof PEOPLE) {
  const calls: string[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn((url: string) => {
      calls.push(url);
      const json = (body: unknown, status = 200) =>
        Promise.resolve(new Response(JSON.stringify(body), { status }));
      if (url === "/v1/auth/config")
        return json({ google_client_id: "c", demo_login_enabled: false });
      if (url === "/v1/auth/refresh")
        return json({
          access_token: `tok-${role}`,
          token_type: "bearer",
          expires_in: 900,
          user: PEOPLE[role],
        });
      if (url === "/v1/events") return new Promise(() => {});
      if (url === "/v1/approvals")
        return role === "manager"
          ? json({ ok: true, items: [approval()] })
          : json({ ok: false, code: "FORBIDDEN", message: "Only managers can see approvals" }, 403);
      if (url === "/v1/dashboard")
        return role === "manager"
          ? json(managerDashboard())
          : role === "ops"
            ? json(opsDashboard())
            : json({ ok: false, code: "FORBIDDEN", message: "Not allowed" }, 403);
      if (url === "/v1/jobs") return json([]);
      if (url === "/v1/jobs/available") return json([]);
      if (url === "/v1/auth/me") return json(PEOPLE[role]);
      return json({});
    }),
  );
  return calls;
}

function open(path: string) {
  render(
    <MemoryRouter initialEntries={[path]}>
      <App />
      <Where />
    </MemoryRouter>,
  );
}

afterEach(() => {
  vi.unstubAllGlobals();
  localStorage.clear();
});

describe("role isolation in the web app", () => {
  it.each(["/tech", "/ops", "/profile-x", "/"])(
    "keeps a manager on /manager when they open %s",
    async (path) => {
      serve("manager");
      open(path);
      await screen.findByRole("heading", { name: "Approvals" });
      await waitFor(() => expect(screen.getByTestId("where")).toHaveTextContent("/manager"));
      const nav = screen.getByRole("navigation", { name: "Screens" });
      expect([...nav.querySelectorAll("a")].map((a) => a.getAttribute("href"))).toEqual([
        "/manager",
        "/manager/team",
        "/manager/history",
      ]);
      expect(screen.queryByRole("tab", { name: "Dispatch" })).not.toBeInTheDocument();
    },
  );

  it.each(["/manager", "/ops", "/nowhere"])(
    "keeps a technician on /tech when they open %s",
    async (path) => {
      const calls = serve("technician");
      open(path);
      await waitFor(() => expect(screen.getByTestId("where")).toHaveTextContent("/tech"));
      expect(screen.queryByRole("heading", { name: "Approvals" })).not.toBeInTheDocument();
      expect(screen.queryByRole("tab", { name: "Dispatch" })).not.toBeInTheDocument();
      expect(calls).not.toContain("/v1/approvals");
      expect(calls).not.toContain("/v1/dashboard");
    },
  );

  it.each(["/manager", "/tech", "/nowhere"])(
    "keeps Ops on /ops when they open %s and never asks for approvals",
    async (path) => {
      const calls = serve("ops");
      open(path);
      await screen.findByRole("heading", { level: 1, name: "Overview" });
      await waitFor(() => expect(screen.getByTestId("where")).toHaveTextContent("/ops"));
      await screen.findByRole("region", { name: "Jobs by stage" });
      expect(
        screen.queryByRole("button", { name: /approve|review and decide/i }),
      ).not.toBeInTheDocument();
      expect(screen.queryByText(/Needs your OK/)).not.toBeInTheDocument();
      expect(calls).not.toContain("/v1/approvals");
    },
  );

  it.each(["technician", "manager", "ops"] as const)(
    "lets a %s open their own profile and sign out from it",
    async (role) => {
      serve(role);
      open("/profile");
      expect(await screen.findByRole("heading", { name: PEOPLE[role].name })).toBeInTheDocument();
      await userEvent.click(
        screen.getByRole("button", { name: new RegExp(`Profile: ${PEOPLE[role].name}`) }),
      );
      expect(screen.getByRole("menuitem", { name: "Sign out" })).toBeInTheDocument();
    },
  );

  it("opens the profile page from the name menu", async () => {
    serve("manager");
    open("/manager");
    await screen.findByRole("heading", { name: "Approvals" });
    await userEvent.click(screen.getByRole("button", { name: /Profile: Priya/ }));
    await userEvent.click(screen.getByRole("menuitem", { name: "Profile" }));
    expect(await screen.findByRole("heading", { name: "Priya" })).toBeInTheDocument();
    expect(screen.getByTestId("where")).toHaveTextContent("/profile");
  });

  it("answers a technician's dashboard request with a 403 the web can read, not a crash", async () => {
    const fetchFn = vi.fn().mockResolvedValue(
      new Response(JSON.stringify({ ok: false, code: "FORBIDDEN", message: "Not allowed" }), {
        status: 403,
      }),
    );
    const api = createApi("tok", fetchFn as unknown as typeof fetch);
    await expect(api.getDashboard!()).rejects.toMatchObject({
      status: 403,
      code: "FORBIDDEN",
    });
    await expect(api.getDashboard!()).rejects.toBeInstanceOf(ApiError);
    expect(fetchFn).toHaveBeenCalledWith(
      "/v1/dashboard",
      expect.objectContaining({
        headers: expect.objectContaining({ Authorization: "Bearer tok" }),
      }),
    );
  });
});
