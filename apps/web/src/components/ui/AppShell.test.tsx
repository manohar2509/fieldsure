import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";
import { AppShell } from "./AppShell";

function shell(props: Partial<Parameters<typeof AppShell>[0]> = {}) {
  return render(
    <MemoryRouter initialEntries={["/manager"]}>
      <AppShell user={{ name: "Priya Rao", roleLabel: "Manager" }} {...props}>
        <main>Role content</main>
      </AppShell>
    </MemoryRouter>,
  );
}

describe("AppShell", () => {
  it("shows the same brand and the role content in the slot", () => {
    shell();
    expect(screen.getByRole("banner")).toHaveTextContent("FieldSure");
    expect(screen.getByText("Role content")).toBeInTheDocument();
  });

  it("keeps Sign out in the avatar menu for every role", async () => {
    const onSignOut = vi.fn();
    shell({ onSignOut });
    await userEvent.click(screen.getByRole("button", { name: /Profile: Priya Rao, Manager/ }));
    await userEvent.click(screen.getByRole("menuitem", { name: "Sign out" }));
    expect(onSignOut).toHaveBeenCalledTimes(1);
  });

  it("shows tabs as links for manager and Ops", () => {
    shell({ nav: [{ to: "/manager", label: "Approvals" }] });
    expect(screen.getByRole("link", { name: "Approvals" })).toHaveAttribute("aria-current", "page");
  });

  it("shows a back arrow and the job title for a technician", async () => {
    const onClick = vi.fn();
    shell({
      frame: "phone",
      back: { label: "Back to jobs", onClick },
      title: "Aurora Mall",
      subtitle: "SN-1",
    });
    expect(screen.getByRole("heading", { level: 1, name: "Aurora Mall" })).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Back to jobs" }));
    expect(onClick).toHaveBeenCalled();
    expect(document.querySelector(".app-shell-phone")).not.toBeNull();
  });

  it("shows a plain menu button when nobody is signed in (dev and tests)", () => {
    shell({ user: undefined, menu: { label: "Menu", onClick: () => undefined } });
    expect(screen.getByRole("button", { name: "Menu" })).toBeInTheDocument();
  });
});
