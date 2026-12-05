import { act, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { formatRupees } from "../../core/money";
import { ApprovalSheet } from "./ApprovalSheet";
import { EmptyState } from "./EmptyState";
import { LimitMeter } from "./LimitMeter";
import { ReadbackCardShell } from "./ReadbackShell";
import { RiskBadge } from "./RiskBadge";
import { Skeleton } from "./Skeleton";
import { ToastRegion, TOAST_LIFETIME_MS, useToasts } from "./Toasts";
import { Chip } from "./Chip";

afterEach(() => vi.useRealTimers());

describe("Chip and EmptyState", () => {
  it("keeps the state in words", () => {
    render(<Chip tone="warn">Manager review pending</Chip>);
    expect(screen.getByText("Manager review pending")).toBeInTheDocument();
  });

  it("says what is true, what happens next and offers one action", () => {
    render(
      <EmptyState title="Nothing is waiting for you." action={<button>Refresh</button>}>
        New requests appear here.
      </EmptyState>,
    );
    expect(screen.getByRole("heading", { name: "Nothing is waiting for you." })).toBeVisible();
    expect(screen.getByText("New requests appear here.")).toBeVisible();
    expect(screen.getByRole("button", { name: "Refresh" })).toBeVisible();
  });
});

describe("Skeleton", () => {
  beforeEach(() => vi.useFakeTimers());

  it("shows nothing for the first 200 ms, then the placeholder", () => {
    const { container } = render(<Skeleton />);
    expect(container.firstChild).toBeNull();
    act(() => void vi.advanceTimersByTime(200));
    expect(container.querySelectorAll(".skeleton")).toHaveLength(3);
  });

  it("becomes an error with a retry after 8 s", async () => {
    const onRetry = vi.fn();
    render(<Skeleton onRetry={onRetry} />);
    act(() => void vi.advanceTimersByTime(8000));
    expect(screen.getByRole("alert")).toHaveTextContent("This is taking too long.");
    screen.getByRole("button", { name: "Try again" }).click();
    expect(onRetry).toHaveBeenCalled();
  });
});

describe("Toast", () => {
  function Harness() {
    const { toasts, push, dismiss } = useToasts();
    return (
      <>
        <button onClick={() => push("Saved")}>push</button>
        <ToastRegion toasts={toasts} onDismiss={dismiss} />
      </>
    );
  }

  it("goes after 5 s, and holds while hovered", async () => {
    vi.useFakeTimers();
    render(<Harness />);
    act(() => screen.getByText("push").click());
    const toast = screen.getByRole("status");
    act(() => void vi.advanceTimersByTime(TOAST_LIFETIME_MS - 1000));
    await act(async () => {
      toast.dispatchEvent(new MouseEvent("mouseover", { bubbles: true }));
      toast.dispatchEvent(new MouseEvent("mouseenter"));
    });
    act(() => void vi.advanceTimersByTime(20000));
    expect(screen.getByText("Saved")).toBeInTheDocument();
    await act(async () => {
      toast.dispatchEvent(new MouseEvent("mouseout", { bubbles: true }));
      toast.dispatchEvent(new MouseEvent("mouseleave"));
    });
    act(() => void vi.advanceTimersByTime(1100));
    expect(screen.queryByText("Saved")).toBeNull();
  });
});

describe("RiskBadge", () => {
  it("shows the findings and the rule, never a score", async () => {
    render(
      <RiskBadge
        level="review"
        reasons={[
          { text: "This part was replaced recently", rule: "repeat_repair" },
          { text: "More than your limit" },
        ]}
      />,
    );
    const toggle = screen.getByRole("button", { name: "Review, 2 reasons" });
    expect(toggle).toHaveAttribute("aria-expanded", "false");
    await userEvent.click(toggle);
    expect(screen.getByText(/This part was replaced recently/)).toBeVisible();
    expect(screen.getByText("repeat_repair")).toBeVisible();
    expect(document.body.textContent).not.toMatch(/\b\d{1,3}\s*\/\s*100\b/);
  });

  it("is a plain chip when clear", () => {
    render(<RiskBadge level="clear" reasons={[]} />);
    expect(screen.getByText("Clear")).toBeInTheDocument();
    expect(screen.queryByRole("button")).toBeNull();
  });
});

describe("LimitMeter", () => {
  it("labels each mark in words with its amount and hatches the part over the lowest", () => {
    const { container } = render(
      <LimitMeter
        totalPaise={640000}
        totalLabel="This order"
        marks={[
          { label: "Your limit", paise: 300000 },
          { label: "Client limit", paise: 1000000 },
        ]}
        format={formatRupees}
      />,
    );
    expect(screen.getByRole("img")).toHaveAccessibleName(/Your limit/);
    expect(container.textContent).toContain("Your limit");
    expect(container.querySelector("[data-over]")).not.toBeNull();
  });

  it("has no over part when the order is inside every limit", () => {
    const { container } = render(
      <LimitMeter
        totalPaise={1000}
        totalLabel="This order"
        marks={[{ label: "Your limit", paise: 300000 }]}
        format={formatRupees}
      />,
    );
    expect(container.querySelector("[data-over]")).toBeNull();
  });
});

describe("ApprovalSheet", () => {
  function sheet(versionKey: string, onApprove = vi.fn()) {
    return (
      <ApprovalSheet
        title="Approve repair"
        closeLabel="Close"
        approveLabel="Approve"
        rejectLabel="Reject"
        safetyLine="You approve exactly this order."
        versionKey={versionKey}
        onApprove={onApprove}
        onReject={() => undefined}
        onClose={() => undefined}
      >
        <p>2 kg R410A</p>
      </ApprovalSheet>
    );
  }

  it("has Approve in the document and enabled at the first frame, and focus is not on it", () => {
    vi.useFakeTimers();
    render(sheet("a:1"));
    const approve = screen.getByRole("button", { name: "Approve" });
    expect(approve).toBeEnabled();
    expect(approve).not.toHaveFocus();
    expect(screen.getByRole("button", { name: "Close" })).toHaveFocus();
  });

  it("switches Approve off for one second after the order changed under the manager", () => {
    vi.useFakeTimers();
    const { rerender } = render(sheet("a:1"));
    rerender(sheet("a:2"));
    expect(screen.getByRole("button", { name: "Approve" })).toBeDisabled();
    act(() => void vi.advanceTimersByTime(1000));
    expect(screen.getByRole("button", { name: "Approve" })).toBeEnabled();
  });
});

describe("ReadbackCardShell", () => {
  it("shows the server's words as given and a tap backup, with what was said inline", async () => {
    const onTap = vi.fn();
    render(
      <ReadbackCardShell
        lines={[{ quantity: "2 kg", name: "R410A", source: "from van V-17" }]}
        total="₹6,400"
        phrase="HAAN CONFIRM"
        tapLabel="Confirm"
        onTap={onTap}
        heard={["2 kg R410A"]}
        heardLabel="What was said"
      />,
    );
    expect(screen.getByText("2 kg")).toBeVisible();
    expect(screen.getByText("HAAN CONFIRM")).toBeVisible();
    await userEvent.click(screen.getByRole("button", { name: "Confirm" }));
    expect(onTap).toHaveBeenCalled();
    await userEvent.click(screen.getByRole("button", { name: "What was said" }));
    expect(screen.getByText("2 kg R410A")).toBeVisible();
  });
});
