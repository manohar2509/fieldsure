import { act, fireEvent, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import { Sheet } from "./Sheet";

describe("Sheet focus", () => {
  it("keeps focus on a setting when live updates rerender with a fresh close callback", async () => {
    const oldClose = vi.fn();
    const newClose = vi.fn();
    const view = render(
      <Sheet title="Settings" closeLabel="Close" onClose={oldClose}>
        <input aria-label="Name" />
      </Sheet>,
    );
    const input = screen.getByRole("textbox", { name: "Name" });
    await userEvent.click(input);
    view.rerender(
      <Sheet title="Settings" closeLabel="Close" onClose={newClose}>
        <input aria-label="Name" />
      </Sheet>,
    );
    expect(input).toHaveFocus();
    await userEvent.keyboard("{Escape}");
    expect(newClose).toHaveBeenCalledOnce();
    expect(oldClose).not.toHaveBeenCalled();
  });

  it("traps Tab and Shift Tab and restores the surviving trigger on close", async () => {
    const trigger = document.createElement("button");
    trigger.textContent = "Profile";
    document.body.append(trigger);
    trigger.focus();
    const view = render(
      <Sheet title="Settings" closeLabel="Close" onClose={vi.fn()}>
        <button type="button">Last setting</button>
      </Sheet>,
    );
    const close = screen.getByRole("button", { name: "Close" });
    const last = screen.getByRole("button", { name: "Last setting" });
    expect(close).toHaveFocus();
    await userEvent.tab({ shift: true });
    expect(last).toHaveFocus();
    await userEvent.tab();
    expect(close).toHaveFocus();
    view.unmount();
    expect(trigger).toHaveFocus();
    trigger.remove();
  });
});

describe("Sheet exit", () => {
  afterEach(() => {
    vi.useRealTimers();
    vi.unstubAllGlobals();
  });

  it("plays the 200 ms exit before it tells the owner, when motion is allowed", async () => {
    vi.useFakeTimers();
    vi.stubGlobal("matchMedia", () => ({ matches: false }));
    const onClose = vi.fn();
    render(
      <Sheet title="Details" closeLabel="Close" onClose={onClose}>
        <p>body</p>
      </Sheet>,
    );
    fireEvent.keyDown(document, { key: "Escape" });
    expect(onClose).not.toHaveBeenCalled();
    expect(document.querySelector(".sheet-backdrop.closing")).not.toBeNull();
    act(() => void vi.advanceTimersByTime(200));
    expect(onClose).toHaveBeenCalledTimes(1);
  });

  it("closes at once when motion is reduced", () => {
    vi.stubGlobal("matchMedia", () => ({ matches: true }));
    const onClose = vi.fn();
    render(
      <Sheet title="Details" closeLabel="Close" onClose={onClose}>
        <p>body</p>
      </Sheet>,
    );
    fireEvent.keyDown(document, { key: "Escape" });
    expect(onClose).toHaveBeenCalledTimes(1);
  });
});
