import { act, fireEvent, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { EmptyState } from "./EmptyState";
import { ToastRegion, useToasts } from "./Toasts";
import { UserMenu } from "./UserMenu";

describe("UserMenu", () => {
  it("keeps Sign out inside a menu that shows the name and the role", async () => {
    const onSignOut = vi.fn();
    render(<UserMenu name="Priya Rao" roleLabel="Manager" onSignOut={onSignOut} />);
    expect(screen.queryByRole("menuitem", { name: "Sign out" })).not.toBeInTheDocument();
    const trigger = screen.getByRole("button", { name: "Profile: Priya Rao, Manager" });
    expect(trigger).toHaveAttribute("aria-expanded", "false");
    await userEvent.click(trigger);
    expect(trigger).toHaveAttribute("aria-expanded", "true");
    expect(screen.getByText("PR")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("menuitem", { name: "Sign out" }));
    expect(onSignOut).toHaveBeenCalledOnce();
  });

  it("closes on Escape", async () => {
    render(<UserMenu name="Priya" roleLabel="Manager" onSignOut={() => undefined} />);
    await userEvent.click(screen.getByRole("button", { name: /Priya/ }));
    await userEvent.keyboard("{Escape}");
    expect(screen.queryByRole("menu")).not.toBeInTheDocument();
  });
});

describe("EmptyState", () => {
  it("says what is empty and what happens next", () => {
    render(<EmptyState title="Nothing yet">Events appear here.</EmptyState>);
    expect(screen.getByRole("heading", { name: "Nothing yet" })).toBeInTheDocument();
    expect(screen.getByText("Events appear here.")).toBeInTheDocument();
  });
});

function ToastDemo() {
  const { toasts, push, dismiss } = useToasts();
  return (
    <>
      <button type="button" onClick={() => push("Saved.")}>
        ok
      </button>
      <button type="button" onClick={() => push("Broke.", true)}>
        bad
      </button>
      <ToastRegion toasts={toasts} onDismiss={dismiss} />
    </>
  );
}

describe("Toasts", () => {
  it("announces a message politely and an error as an alert, and dismisses on request", async () => {
    render(<ToastDemo />);
    await userEvent.click(screen.getByRole("button", { name: "ok" }));
    expect(screen.getByRole("status")).toHaveTextContent("Saved.");
    await userEvent.click(screen.getByRole("button", { name: "bad" }));
    expect(screen.getByRole("alert")).toHaveTextContent("Broke.");
    await userEvent.click(screen.getAllByRole("button", { name: "Dismiss" })[1]!);
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });

  it("removes a plain message by itself", () => {
    vi.useFakeTimers();
    try {
      render(<ToastDemo />);
      fireEvent.click(screen.getByRole("button", { name: "ok" }));
      expect(screen.getByRole("status")).toBeInTheDocument();
      act(() => {
        vi.advanceTimersByTime(6100);
      });
      expect(screen.queryByRole("status")).not.toBeInTheDocument();
    } finally {
      vi.useRealTimers();
    }
  });
});
