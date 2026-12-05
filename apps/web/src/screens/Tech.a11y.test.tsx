import { act, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { Basket } from "../components/tech/Basket";
import { WaitingView } from "../components/tech/WaitingView";
import { copyFor } from "../core/copy";
import { toDraftModel } from "../core/draftModel";
import { markFirstRunDone, resetPrefsCache } from "../core/prefs";
import { draft, fakes, job, renderWith } from "../test/fakes";
import { Tech } from "./Tech";

const copy = copyFor("en");

beforeEach(() => markFirstRunDone("T-17"));
afterEach(() => {
  vi.useRealTimers();
  localStorage.clear();
  resetPrefsCache();
});

const FOCUSABLE = "a[href], button:not([disabled]), input, select, textarea, summary";

describe("technician accessibility", () => {
  it("keeps focus order: back first, the pinned action last", async () => {
    const fake = fakes({ jobs: [job({ draft_id: null, draft_version: null, phase: "IDLE" })] });
    renderWith(fake, <Tech />);
    await userEvent.click(await screen.findByRole("button", { name: "START" }));
    await screen.findByRole("heading", { level: 1, name: "Aurora Mall" });
    const order = [...document.querySelectorAll<HTMLElement>(FOCUSABLE)];
    expect(order[0]).toHaveAccessibleName("Back to jobs");
    expect(order[order.length - 1]).toHaveTextContent("START");
  });

  it("announces the state in one polite region and keeps the manager seconds out of it", () => {
    const waiting = toDraftModel(draft({ phase: "AWAITING_APPROVAL" }));
    const { container, rerender } = render(<WaitingView draft={waiting} copy={copy} seconds={1} />);
    expect(container.querySelector("[aria-live], [role='status'], [role='alert']")).toBeNull();
    rerender(<WaitingView draft={waiting} copy={copy} seconds={2} />);
    expect(container.querySelector("[aria-live], [role='status'], [role='alert']")).toBeNull();
  });

  it("marks a changed line with no timer, and the mark stays until the next change", () => {
    vi.useFakeTimers();
    const first = toDraftModel(draft({ version: 1 }));
    const view = draft({ version: 2 });
    view.lines = [{ ...view.lines[0]!, qty: view.lines[0]!.qty + 1000 }, ...view.lines.slice(1)];
    const { rerender } = render(<Basket draft={first} kinds={{}} copy={copy} />);
    rerender(<Basket draft={toDraftModel(view)} kinds={{}} copy={copy} />);
    expect(screen.getByText("Changed")).toBeInTheDocument();
    act(() => void vi.advanceTimersByTime(60000));
    expect(screen.getByText("Changed")).toBeInTheDocument();
    const same = { ...view, version: 3 };
    rerender(<Basket draft={toDraftModel(same)} kinds={{}} copy={copy} />);
    expect(screen.queryByText("Changed")).not.toBeInTheDocument();
  });

  it("shows the pending manager wait and the read-back with the never-fade marker", async () => {
    const fake = fakes({
      jobs: [job({ phase: "AWAITING_APPROVAL" })],
      draft: draft({ phase: "AWAITING_APPROVAL" }),
    });
    const { container } = renderWith(fake, <Tech />);
    await screen.findByText("Needs your manager");
    expect(container.querySelector("[data-never-fade='true']")).not.toBeNull();
  });
});
