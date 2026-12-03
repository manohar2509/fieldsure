import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { ApiError } from "../core/api";
import { draft, fakes, renderWith } from "../test/fakes";
import { ReadbackCard } from "./ReadbackCard";

const prepared = () =>
  draft({
    phase: "READING_BACK",
    confirmation: {
      state: "opened",
      version: 2,
      canonical_hash: "0123456789abcdef0123",
      readback_text: "Final: authorise 2 kg gas. Customer charge ₹6,400. Repair is not complete.",
      expires_at: new Date(Date.now() + 30000).toISOString(),
    },
  });

describe("ReadbackCard", () => {
  it("displays the server text and submits only the displayed version and hash", async () => {
    const fake = fakes();
    const refresh = vi.fn();
    renderWith(fake, <ReadbackCard draft={prepared()} connected onConfirmed={refresh} />);
    expect(screen.getByText(/Final: authorise 2 kg gas/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Confirm version 2" }));
    expect(fake.api.confirm).toHaveBeenCalledWith("D-1", {
      version: 2,
      hash: "0123456789abcdef0123",
    });
    expect(refresh).toHaveBeenCalled();
    expect(screen.getByRole("button", { name: "Confirm version 2" })).toBeDisabled();
  });

  it("refuses expired, foreign-version and disconnected cards", () => {
    const fake = fakes();
    const view = prepared();
    view.confirmation!.expires_at = new Date(Date.now() - 1).toISOString();
    const { rerender } = renderWith(
      fake,
      <ReadbackCard draft={view} connected onConfirmed={() => {}} />,
    );
    expect(screen.getByRole("button", { name: "Confirm version 2" })).toBeDisabled();
    view.confirmation!.expires_at = new Date(Date.now() + 30000).toISOString();
    view.confirmation!.version = 1;
    rerender(<ReadbackCard draft={view} connected onConfirmed={() => {}} />);
    expect(screen.getByRole("button", { name: "Confirm version 2" })).toBeDisabled();
    view.confirmation!.version = 2;
    rerender(<ReadbackCard draft={view} connected={false} onConfirmed={() => {}} />);
    expect(screen.getByRole("button", { name: "Confirm version 2" })).toBeDisabled();
    expect(fake.api.confirm).not.toHaveBeenCalled();
  });

  it("disables stale confirmation after server refusal and never retries it", async () => {
    const fake = fakes();
    fake.api.confirm.mockRejectedValue(new ApiError(409, "STALE_VERSION", "Draft changed"));
    renderWith(fake, <ReadbackCard draft={prepared()} connected onConfirmed={() => {}} />);
    await userEvent.click(screen.getByRole("button", { name: "Confirm version 2" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Draft changed");
    await waitFor(() =>
      expect(screen.getByRole("button", { name: "Confirm version 2" })).toBeDisabled(),
    );
    expect(fake.api.confirm).toHaveBeenCalledTimes(1);
  });

  it("confirms the cancellation revision and closes it after an over-release refusal", async () => {
    const fake = fakes();
    const view = prepared();
    view.kind = "cancel";
    view.confirmation!.readback_text = "Cancel 2 kg gas. Remaining customer estimate ₹0.";
    fake.api.confirm.mockRejectedValue(new ApiError(409, "OVER_RELEASE", "Reservation changed"));
    renderWith(fake, <ReadbackCard draft={view} connected onConfirmed={() => {}} />);
    expect(
      screen.getByRole("heading", { name: "Review cancellation before confirming" }),
    ).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Confirm version 2" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Reservation changed");
    expect(screen.getByRole("button", { name: "Confirm version 2" })).toBeDisabled();
    expect(fake.api.confirm).toHaveBeenCalledTimes(1);
  });
});
