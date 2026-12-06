// Scenario matrix for the technician job screen: the screen must always show the server's current
// draft version and approval state, and must never step back to an older one. Each test names
// the scenario it covers; docs/runbook.md lists them with their results.

import { act, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import type { ReactNode } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { DraftView } from "../core/api";
import { markFirstRunDone, resetPrefsCache } from "../core/prefs";
import { ServicesProvider, type Services } from "../services";
import { draft, fakes, job, renderWith, type Fakes } from "../test/fakes";
import { Tech } from "./Tech";

beforeEach(() => markFirstRunDone("T-17"));
afterEach(() => {
  localStorage.clear();
  resetPrefsCache();
  vi.useRealTimers();
});

const waiting = (over: Partial<DraftView> = {}) => draft({ phase: "AWAITING_APPROVAL", ...over });
const approved = (over: Partial<DraftView> = {}) =>
  draft({
    phase: "APPROVED",
    approvals: [decision("approved", 2)],
    ...over,
  });

function decision(kind: "approved" | "rejected", version: number, superseded = false) {
  return {
    version,
    canonical_hash: "0123456789abcdef0123",
    decision: kind,
    superseded,
    manager_id: "M-03",
    decided_at: "2026-12-03T10:00:00Z",
  };
}

const waitingJob = () => job({ phase: "AWAITING_APPROVAL" });

async function openWaiting(over: Parameters<typeof fakes>[0] = {}) {
  const fake = fakes({ jobs: [waitingJob()], draft: waiting(), ...over });
  renderWith(fake, <Tech />);
  await screen.findByText("The manager is looking");
  return fake;
}

describe("approval reaches the technician screen", () => {
  it("S1 approve while the technician is on the screen", async () => {
    const fake = await openWaiting();
    fake.api.getDraft.mockResolvedValue(approved());
    fake.emit({ event: "approval.decided", work_order_id: "WO-4412", draft_id: "D-1", version: 2 });
    expect(await screen.findByText("The manager said yes")).toBeInTheDocument();
    expect(screen.queryByText("The manager is looking")).not.toBeInTheDocument();
  });

  it("S2 approve while the technician has left and come back: no empty screen on return", async () => {
    const fake = await openWaiting();
    await userEvent.click(screen.getByRole("button", { name: /back/i }));
    await screen.findByRole("heading", { name: "Needs you now" });
    // The manager answers while the technician is on the list.
    fake.api.getDraft.mockResolvedValue(approved());
    fake.api.listJobs.mockResolvedValue([job({ phase: "APPROVED" })]);
    fake.emit({ event: "approval.decided", work_order_id: "WO-4412", draft_id: "D-1", version: 2 });
    await waitFor(() => expect(fake.api.listJobs).toHaveBeenCalledTimes(2));
    // The next answer for the job is slow; the screen must not show "nothing written yet".
    let release!: (value: DraftView) => void;
    fake.api.getDraft.mockReturnValue(new Promise<DraftView>((resolve) => (release = resolve)));
    await userEvent.click(await screen.findByRole("button", { name: "START" }));
    expect(screen.queryByText(/Nothing written yet|Say the repair/i)).not.toBeInTheDocument();
    expect(screen.queryByText("The manager is looking")).not.toBeInTheDocument();
    await act(async () => release(approved()));
    expect(await screen.findByText("The manager said yes")).toBeInTheDocument();
  });

  it("S2b entering a job whose draft is still loading shows a wait line, not the empty state", async () => {
    let release!: (value: DraftView) => void;
    const fake = fakes({ jobs: [waitingJob()] });
    fake.api.getDraft.mockReturnValue(new Promise<DraftView>((resolve) => (release = resolve)));
    renderWith(fake, <Tech />);
    expect(await screen.findByText("Opening FieldSure…")).toBeInTheDocument();
    expect(screen.queryByText("The manager is looking")).not.toBeInTheDocument();
    await act(async () => release(waiting()));
    expect(await screen.findByText("The manager is looking")).toBeInTheDocument();
  });

  it("S3 approve while the event stream is reconnecting: the resync after reconnect shows it", async () => {
    const fake = await openWaiting();
    // The approval event was lost while the stream was down. Nothing arrives but the resync.
    fake.api.getDraft.mockResolvedValue(approved());
    fake.resync();
    expect(await screen.findByText("The manager said yes")).toBeInTheDocument();
  });

  it("S4 reject: the manager's no shows and the old waiting screen goes", async () => {
    const fake = await openWaiting();
    fake.api.getDraft.mockResolvedValue(
      draft({ phase: "DRAFTING", approvals: [decision("rejected", 2)] }),
    );
    fake.emit({ event: "approval.decided", work_order_id: "WO-4412", draft_id: "D-1", version: 2 });
    expect(
      await screen.findByRole("heading", { name: /^The manager said no/ }),
    ).toBeInTheDocument();
    expect(screen.queryByText("The manager is looking")).not.toBeInTheDocument();
  });

  it("S4b a no for an older version is not shown after a correction", async () => {
    const fake = fakes({
      jobs: [job({ phase: "DRAFTING" })],
      draft: draft({ version: 3, approvals: [decision("rejected", 2, true)] }),
    });
    renderWith(fake, <Tech />);
    await userEvent.click(await screen.findByRole("button", { name: "START" }));
    await screen.findByRole("heading", { level: 1, name: "Aurora Mall" });
    expect(await screen.findByText("3 kg")).toBeInTheDocument();
    expect(screen.queryByText(/^The manager said no/)).not.toBeInTheDocument();
  });

  it("S5 a correction voids an approval: the new version replaces the approved screen", async () => {
    const fake = fakes({ jobs: [job({ phase: "APPROVED" })], draft: approved() });
    renderWith(fake, <Tech />);
    await screen.findByText("The manager said yes");
    fake.api.getDraft.mockResolvedValue(
      draft({
        version: 3,
        phase: "AWAITING_APPROVAL",
        approvals: [decision("approved", 2, true)],
      }),
    );
    fake.emit({ event: "approval.superseded", work_order_id: "WO-4412", draft_id: "D-1" });
    fake.emit({ event: "draft.patched", work_order_id: "WO-4412", draft_id: "D-1", version: 3 });
    expect(await screen.findByText("Approval changed")).toBeInTheDocument();
    expect(screen.getByText("The manager is looking")).toBeInTheDocument();
    expect(screen.queryByText("The manager said yes")).not.toBeInTheDocument();
  });

  it("S6 two quick approval events end on the approved screen with at most one load in flight", async () => {
    const fake = await openWaiting();
    let inFlight = 0;
    let peak = 0;
    fake.api.getDraft.mockImplementation(async () => {
      inFlight += 1;
      peak = Math.max(peak, inFlight);
      await new Promise((resolve) => setTimeout(resolve, 20));
      inFlight -= 1;
      return approved();
    });
    fake.emit({ event: "approval.decided", work_order_id: "WO-4412", draft_id: "D-1", version: 2 });
    fake.emit({ event: "approval.decided", work_order_id: "WO-4412", draft_id: "D-1", version: 2 });
    expect(await screen.findByText("The manager said yes")).toBeInTheDocument();
    expect(peak).toBe(1);
  });

  it("S7 an approval event before the draft update: an older draft answer cannot undo what is shown", async () => {
    const fake = fakes({
      jobs: [job({ phase: "APPROVED" })],
      draft: approved({ version: 3 }),
    });
    renderWith(fake, <Tech />);
    await screen.findByText("The manager said yes");
    // A late answer for version 2 (still waiting) arrives after version 3 is on screen.
    fake.api.getDraft.mockResolvedValue(waiting({ version: 2 }));
    fake.emit({ event: "approval.decided", work_order_id: "WO-4412", draft_id: "D-1", version: 3 });
    await waitFor(() => expect(fake.api.getDraft).toHaveBeenCalledTimes(2));
    await act(async () => {
      await Promise.resolve();
    });
    expect(screen.getByText("The manager said yes")).toBeInTheDocument();
    expect(screen.queryByText("The manager is looking")).not.toBeInTheDocument();
  });

  it("S8 duplicate and out-of-order events settle on the server's current state", async () => {
    const fake = await openWaiting();
    fake.api.getDraft.mockResolvedValue(approved());
    fake.emit({ event: "confirmation.window", work_order_id: "WO-4412", draft_id: "D-1" });
    fake.emit({ event: "approval.decided", work_order_id: "WO-4412", draft_id: "D-1", version: 2 });
    fake.emit({
      event: "approval.requested",
      work_order_id: "WO-4412",
      draft_id: "D-1",
      version: 1,
    });
    fake.emit({ event: "approval.decided", work_order_id: "WO-4412", draft_id: "D-1", version: 2 });
    fake.emit({ event: "unknown.event" });
    expect(await screen.findByText("The manager said yes")).toBeInTheDocument();
    await act(async () => {
      await new Promise((resolve) => setTimeout(resolve, 30));
    });
    expect(screen.getByText("The manager said yes")).toBeInTheDocument();
  });

  it("S9 token refresh mid flow: the replaced stream resyncs and shows an approval sent in the gap", async () => {
    const first = fakes({ jobs: [waitingJob()], draft: waiting() });
    const next = fakes({ jobs: [waitingJob()], draft: approved() });
    let services: Services = first.services;
    const wrap = (children: ReactNode) => (
      <MemoryRouter>
        <ServicesProvider value={services}>{children}</ServicesProvider>
      </MemoryRouter>
    );
    const view = render(wrap(<Tech />));
    await screen.findByText("The manager is looking");
    services = next.services;
    view.rerender(wrap(<Tech />));
    expect(await screen.findByText("The manager said yes")).toBeInTheDocument();
  });

  it("S10 two tabs on the same job both follow the server", async () => {
    // Each tab has its own event stream and its own state.
    const tabs = [0, 1].map(() => fakes({ jobs: [waitingJob()], draft: waiting() }));
    const views = tabs.map((fake) =>
      render(
        <MemoryRouter>
          <ServicesProvider value={fake.services}>
            <Tech />
          </ServicesProvider>
        </MemoryRouter>,
      ),
    );
    await waitFor(() => expect(screen.getAllByText("The manager is looking")).toHaveLength(2));
    for (const fake of tabs) fake.api.getDraft.mockResolvedValue(approved());
    // One tab gets the event; the other one only gets a resync after a short drop.
    tabs[0]!.emit({
      event: "approval.decided",
      work_order_id: "WO-4412",
      draft_id: "D-1",
      version: 2,
    });
    tabs[1]!.resync();
    await waitFor(() => expect(screen.getAllByText("The manager said yes")).toHaveLength(2));
    for (const view of views) view.unmount();
  });
});

describe("confirmation window expiry (the manager's and the technician's timers)", () => {
  const reading = (expiresInMs: number): DraftView =>
    draft({
      phase: "READING_BACK",
      approvals: [decision("approved", 2)],
      confirmation: {
        state: "opened",
        version: 2,
        canonical_hash: "0123456789abcdef0123",
        readback_text: "Final: authorise 3 kg gas.",
        expires_at: new Date(Date.now() + expiresInMs).toISOString(),
      },
    });

  it("S11 the server closes the window by the clock: the screen asks again and leaves the closed window", async () => {
    const fake: Fakes = fakes({ jobs: [job({ phase: "READING_BACK" })], draft: reading(1500) });
    renderWith(fake, <Tech />);
    await screen.findByRole("button", { name: "CONFIRM" });
    // After expiry the server has no open window and the phase is APPROVED. No event is sent.
    fake.api.getDraft.mockResolvedValue(approved());
    await waitFor(() => expect(screen.queryByRole("button", { name: "CONFIRM" })).toBeNull(), {
      timeout: 4000,
    });
    expect(screen.getByText("The manager said yes")).toBeInTheDocument();
  });

  it("S12 a new window after expiry replaces the closed one", async () => {
    const fake: Fakes = fakes({ jobs: [job({ phase: "READING_BACK" })], draft: reading(1000) });
    renderWith(fake, <Tech />);
    await screen.findByRole("button", { name: "CONFIRM" });
    fake.api.getDraft.mockResolvedValue(reading(60000));
    fake.emit({ event: "confirmation.window", work_order_id: "WO-4412", draft_id: "D-1" });
    await waitFor(() => expect(screen.getByRole("button", { name: "CONFIRM" })).toBeEnabled());
  });
});
