import { act, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import { ApiError } from "../core/api";
import { CopyProvider } from "../copy";
import { draft, fakes, renderWith, type Fakes } from "../test/fakes";
import { ReadbackCard } from "./ReadbackCard";

const prepared = (state = "opened") =>
  draft({
    phase: "READING_BACK",
    confirmation: {
      state,
      version: 2,
      canonical_hash: "0123456789abcdef0123",
      readback_text: "Final: authorise 2 kg gas. Customer charge ₹6,400. Repair is not complete.",
      expires_at: new Date(Date.now() + 30000).toISOString(),
    },
  });

const confirmButton = () => screen.getByRole("button", { name: /^(CONFIRM|CANCEL)/ });

afterEach(() => vi.useRealTimers());

describe("ReadbackCard", () => {
  it("displays the server text and submits only the displayed version and hash", async () => {
    const fake = fakes();
    const refresh = vi.fn();
    renderWith(fake, <ReadbackCard draft={prepared()} connected onConfirmed={refresh} />);
    expect(screen.getByText(/Final: authorise 2 kg gas/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "CONFIRM" }));
    expect(fake.api.confirm).toHaveBeenCalledWith("D-1", {
      version: 2,
      hash: "0123456789abcdef0123",
    });
    expect(refresh).toHaveBeenCalled();
    expect(screen.getByRole("button", { name: "CONFIRM" })).toBeDisabled();
  });

  it("does not show a version or a hash to the technician", () => {
    renderWith(fakes(), <ReadbackCard draft={prepared()} connected onConfirmed={() => {}} />);
    expect(document.body.textContent).not.toMatch(/version|hash|0123456789/i);
  });

  it("refuses expired, foreign-version and disconnected cards", () => {
    const fake = fakes();
    const view = prepared();
    view.confirmation!.expires_at = new Date(Date.now() - 1).toISOString();
    const { rerender } = renderWith(
      fake,
      <ReadbackCard draft={view} connected onConfirmed={() => {}} />,
    );
    expect(confirmButton()).toBeDisabled();
    view.confirmation!.expires_at = new Date(Date.now() + 30000).toISOString();
    view.confirmation!.version = 1;
    rerender(<ReadbackCard draft={view} connected onConfirmed={() => {}} />);
    expect(confirmButton()).toBeDisabled();
    view.confirmation!.version = 2;
    rerender(<ReadbackCard draft={view} connected={false} onConfirmed={() => {}} />);
    expect(confirmButton()).toBeDisabled();
    expect(fake.api.confirm).not.toHaveBeenCalled();
  });

  it("refuses a window whose hash differs from the draft on screen", () => {
    const fake = fakes();
    const view = prepared();
    view.confirmation!.canonical_hash = "ffffffffffffffffffff";
    renderWith(fake, <ReadbackCard draft={view} connected onConfirmed={() => {}} />);
    expect(confirmButton()).toBeDisabled();
    expect(screen.queryByText(/YES CONFIRM/)).not.toBeInTheDocument();
  });

  it("disables stale confirmation after server refusal and never retries it", async () => {
    const fake = fakes();
    fake.api.confirm.mockRejectedValue(new ApiError(409, "STALE_VERSION", "Draft changed"));
    renderWith(fake, <ReadbackCard draft={prepared()} connected onConfirmed={() => {}} />);
    await userEvent.click(screen.getByRole("button", { name: "CONFIRM" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("The order changed");
    await waitFor(() => expect(confirmButton()).toBeDisabled());
    expect(fake.api.confirm).toHaveBeenCalledTimes(1);
  });

  it("says in plain words when the window ran out on the server", async () => {
    const fake = fakes();
    fake.api.confirm.mockRejectedValue(new ApiError(409, "CONFIRMATION_EXPIRED", "expired"));
    renderWith(fake, <ReadbackCard draft={prepared()} connected onConfirmed={() => {}} />);
    await userEvent.click(screen.getByRole("button", { name: "CONFIRM" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("This read-back is closed");
  });

  it("shows a general failure and keeps the button for another try", async () => {
    const fake = fakes();
    fake.api.confirm.mockRejectedValue(new ApiError(500, null, "boom"));
    renderWith(fake, <ReadbackCard draft={prepared()} connected onConfirmed={() => {}} />);
    await userEvent.click(screen.getByRole("button", { name: "CONFIRM" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Could not confirm");
    expect(confirmButton()).toBeEnabled();
  });

  it("confirms the cancellation revision and closes it after an over-release refusal", async () => {
    const fake = fakes();
    const view = prepared();
    view.kind = "cancel";
    view.confirmation!.readback_text = "Cancel 2 kg gas. Remaining customer estimate ₹0.";
    fake.api.confirm.mockRejectedValue(new ApiError(409, "OVER_RELEASE", "Reservation changed"));
    renderWith(fake, <ReadbackCard draft={view} connected onConfirmed={() => {}} />);
    expect(screen.getByRole("heading", { name: /Cancel/ })).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "CANCEL" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("The order changed");
    expect(screen.getByRole("button", { name: "CANCEL" })).toBeDisabled();
    expect(fake.api.confirm).toHaveBeenCalledTimes(1);
  });
});

describe("ReadbackCard phrase chip and countdown", () => {
  it("shows the phrase while the window is open and lights it when armed", () => {
    const { rerender } = renderWith(
      fakes(),
      <ReadbackCard draft={prepared("opened")} connected onConfirmed={() => {}} />,
    );
    const chip = () => screen.getByText(/YES CONFIRM/).closest(".phrase");
    expect(chip()).not.toHaveClass("lit");
    expect(screen.getByText(/Listen, then confirm/)).toBeInTheDocument();
    rerender(<ReadbackCard draft={prepared("armed")} connected onConfirmed={() => {}} />);
    expect(chip()).toHaveClass("lit");
  });

  it("hides the phrase when the window is closed or has run out", () => {
    const fake = fakes();
    const { rerender } = renderWith(
      fake,
      <ReadbackCard draft={prepared("closed")} connected onConfirmed={() => {}} />,
    );
    expect(screen.queryByText(/YES CONFIRM/)).not.toBeInTheDocument();
    expect(screen.getByText(/This read-back is closed/)).toBeInTheDocument();
    const expired = prepared("armed");
    expired.confirmation!.expires_at = new Date(Date.now() - 1000).toISOString();
    rerender(<ReadbackCard draft={expired} connected onConfirmed={() => {}} />);
    expect(screen.queryByText(/YES CONFIRM/)).not.toBeInTheDocument();
    expect(screen.getByText(/Time is up/)).toBeInTheDocument();
  });

  it("counts down from the server's expiry and disables the button at zero", () => {
    vi.useFakeTimers();
    const fake = fakes();
    renderWith(fake, <ReadbackCard draft={prepared("armed")} connected onConfirmed={() => {}} />);
    expect(screen.getByText("30", { selector: ".ring-number" })).toBeInTheDocument();
    expect(confirmButton()).toBeEnabled();
    act(() => vi.advanceTimersByTime(10000));
    expect(screen.getByText("20", { selector: ".ring-number" })).toBeInTheDocument();
    act(() => vi.advanceTimersByTime(20000));
    expect(confirmButton()).toBeDisabled();
    expect(screen.getByText(/Time is up/)).toBeInTheDocument();
    expect(fake.api.confirm).not.toHaveBeenCalled();
  });

  it("ticks once a second in the last five seconds of an armed window only", () => {
    vi.useFakeTimers();
    const onTick = vi.fn();
    const armed = prepared("armed");
    renderWith(
      fakes(),
      <ReadbackCard draft={armed} connected onConfirmed={() => {}} onTick={onTick} />,
    );
    act(() => vi.advanceTimersByTime(24000));
    expect(onTick).not.toHaveBeenCalled();
    for (let i = 0; i < 5; i++) act(() => vi.advanceTimersByTime(1000));
    expect(onTick).toHaveBeenCalledTimes(5);
  });

  it("does not tick while the window is only open and not yet armed", () => {
    vi.useFakeTimers();
    const onTick = vi.fn();
    renderWith(
      fakes(),
      <ReadbackCard draft={prepared("opened")} connected onConfirmed={() => {}} onTick={onTick} />,
    );
    act(() => vi.advanceTimersByTime(29000));
    expect(onTick).not.toHaveBeenCalled();
  });

  it("shows the phrase in the user's language, with the script variant", () => {
    const fake: Fakes = fakes();
    renderWith(
      fake,
      <CopyProvider language="te-en">
        <ReadbackCard draft={prepared("armed")} connected onConfirmed={() => {}} />
      </CopyProvider>,
    );
    expect(screen.getByText(/AVUNU CONFIRM/)).toBeInTheDocument();
    expect(screen.getByText("అవును కన్ఫర్మ్")).toHaveAttribute("lang", "te");
  });

  it("renders without a provider as English", () => {
    render(<div />);
    renderWith(fakes(), <ReadbackCard draft={prepared()} connected onConfirmed={() => {}} />);
    expect(screen.getByText(/YES CONFIRM/)).toBeInTheDocument();
  });
});
