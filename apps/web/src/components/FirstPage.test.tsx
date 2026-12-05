import { act, cleanup, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { copyFor } from "../core/copy";
import { FirstPageExample } from "./FirstPageExample";
import { LoginView } from "./LoginView";

vi.mock("../core/auth", () => ({ loginDemo: vi.fn(), loginWithGoogle: vi.fn() }));

const config = { google_client_id: null, demo_login_enabled: true };

function page() {
  return render(<LoginView config={config} invitedEmail={null} onSignedIn={() => undefined} />);
}

beforeEach(() => {
  sessionStorage.clear();
  vi.useFakeTimers();
});
afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

describe("first page", () => {
  it("has the headline once for a screen reader and hides the word spans", () => {
    const { container } = page();
    const heading = screen.getByRole("heading", {
      level: 1,
      name: "Say the repair. We check it. You confirm it.",
    });
    expect(heading).toBeInTheDocument();
    const words = heading.querySelectorAll("span");
    expect(words.length).toBeGreaterThan(5);
    words.forEach((word) => expect(word).toHaveAttribute("aria-hidden", "true"));
    expect(container.textContent?.match(/Say the repair/g)?.length).toBeGreaterThanOrEqual(1);
  });

  it("puts sign-in before the example card in the focus order", () => {
    page();
    const signIn = screen.getByRole("region", { name: "Sign in to FieldSure" });
    const example = screen.getByRole("region", { name: "Example, not live" });
    expect(signIn.compareDocumentPosition(example) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    expect(screen.getByText("Demo people")).toBeInTheDocument();
  });

  it("labels the example as not live and plays the steps in turn", () => {
    page();
    expect(screen.getAllByText("Example, not live").length).toBeGreaterThan(0);
    expect(screen.queryByText("Covered by contract")).toBeNull();
    act(() => void vi.advanceTimersByTime(11000));
    expect(screen.getByText("Covered by contract")).toBeInTheDocument();
    expect(screen.getByText(/Manager is looking/)).toBeInTheDocument();
  });

  it("shows everything at once and sets no timers when motion is reduced", () => {
    vi.stubGlobal("matchMedia", (query: string) => ({
      matches: query.includes("reduce"),
      addEventListener: () => undefined,
      removeEventListener: () => undefined,
    }));
    page();
    expect(screen.getByText("Sent to Priya")).toBeInTheDocument();
    cleanup();
    const before = vi.getTimerCount();
    render(<FirstPageExample copy={copyFor("en")} instant={true} />);
    expect(vi.getTimerCount()).toBe(before);
  });

  it("plays once per session: the second visit shows everything at once", () => {
    page().unmount();
    expect(sessionStorage.getItem("fieldsure.first-page-seen")).toBe("1");
    const { container } = page();
    expect(screen.getByText("Sent to Priya")).toBeInTheDocument();
    expect(container.querySelector(".login-instant")).not.toBeNull();
  });

  it("clears its timers on unmount", () => {
    render(<FirstPageExample copy={copyFor("en")} instant={false} />).unmount();
    expect(vi.getTimerCount()).toBe(0);
  });

  it("works when session storage is blocked", () => {
    vi.spyOn(Storage.prototype, "getItem").mockImplementation(() => {
      throw new Error("blocked");
    });
    expect(() => page()).not.toThrow();
  });
});
