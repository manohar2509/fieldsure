import { act, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { copyFor } from "../core/copy";
import { FirstPageExample } from "./FirstPageExample";
import { LoginView } from "./LoginView";

vi.mock("../core/auth", () => ({ loginDemo: vi.fn(), loginWithGoogle: vi.fn() }));

const config = { google_client_id: null, demo_login_enabled: true };

function page() {
  return render(<LoginView config={config} invitedEmail={null} onSignedIn={() => undefined} />);
}

// Steps of one second, so a flow that starts part way through gets its timers set.
function play(ms: number) {
  for (let t = 0; t < ms; t += 1000) act(() => void vi.advanceTimersByTime(1000));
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
    words.forEach((word) => expect(word.closest("[aria-hidden=true]")).not.toBeNull());
    expect(container.textContent?.match(/Say the repair/g)?.length).toBeGreaterThanOrEqual(1);
  });

  it("puts the example before sign-in, with one tab stop for the flow picker", () => {
    page();
    const signIn = screen.getByRole("region", { name: "Sign in to FieldSure" });
    const example = screen.getByRole("region", { name: "Example, not live" });
    expect(example.compareDocumentPosition(signIn) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    const tabs = screen.getAllByRole("tab");
    expect(tabs.map((tab) => tab.getAttribute("tabindex"))).toEqual(["0", "-1", "-1"]);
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

  it("plays on every load, not only the first in a session", () => {
    page().unmount();
    page();
    expect(screen.queryByText("Covered by contract")).toBeNull();
    act(() => void vi.advanceTimersByTime(11000));
    expect(screen.getByText("Sent to Priya")).toBeInTheDocument();
  });

  it("moves on to the next flow by itself and wraps round", () => {
    page();
    const picked = () => screen.getByRole("tab", { selected: true }).textContent;
    expect(picked()).toBe("Approval");
    play(20000);
    expect(picked()).toBe("Covered");
    expect(screen.getByText(/Say “avunu confirm”/)).toBeInTheDocument();
    play(40000);
    expect(["Cancel", "Approval"]).toContain(picked());
  });

  it("starts a flow when its tab is picked, and arrow keys move between tabs", () => {
    page();
    act(() => void vi.advanceTimersByTime(11000));
    fireEvent.click(screen.getByRole("tab", { name: "Cancel" }));
    expect(screen.queryByText("Cancelled and stock put back")).toBeNull();
    act(() => void vi.advanceTimersByTime(9000));
    expect(screen.getByText("Cancelled and stock put back")).toBeInTheDocument();
    fireEvent.keyDown(screen.getByRole("tab", { name: "Cancel" }), { key: "ArrowRight" });
    expect(screen.getByRole("tab", { name: "Approval", selected: true })).toBeInTheDocument();
  });

  it("pause shows the end of the flow and stops the clock", () => {
    page();
    const before = vi.getTimerCount();
    fireEvent.click(screen.getByRole("button", { name: "Pause" }));
    expect(screen.getByText("Sent to Priya")).toBeInTheDocument();
    expect(vi.getTimerCount()).toBeLessThan(before);
    fireEvent.click(screen.getByRole("button", { name: "Play" }));
    expect(screen.queryByText("Sent to Priya")).toBeNull();
  });

  it("still plays with reduced motion, one flow and no looping", () => {
    vi.stubGlobal("matchMedia", (query: string) => ({
      matches: query.includes("reduce"),
      addEventListener: () => undefined,
      removeEventListener: () => undefined,
    }));
    page();
    expect(screen.queryByText("Sent to Priya")).toBeNull();
    act(() => void vi.advanceTimersByTime(60000));
    expect(screen.getByText("Sent to Priya")).toBeInTheDocument();
    expect(screen.getByRole("tab", { selected: true }).textContent).toBe("Approval");
  });

  it("waits until the card is on screen before it starts", () => {
    let report: (entries: { isIntersecting: boolean }[]) => void = () => undefined;
    vi.stubGlobal(
      "IntersectionObserver",
      class {
        constructor(callback: typeof report) {
          report = callback;
        }
        observe() {}
        disconnect() {}
      },
    );
    page();
    act(() => void vi.advanceTimersByTime(12000));
    expect(screen.queryByText("Covered by contract")).toBeNull();
    act(() => report([{ isIntersecting: true }]));
    act(() => void vi.advanceTimersByTime(11000));
    expect(screen.getByText("Covered by contract")).toBeInTheDocument();
  });

  it("clears its timers on unmount", () => {
    render(<FirstPageExample copy={copyFor("en")} />).unmount();
    expect(vi.getTimerCount()).toBe(0);
  });
});
