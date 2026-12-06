import { act, fireEvent, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { UserAccount } from "../core/auth";
import { markFirstRunDone, resetPrefsCache, setPrefs } from "../core/prefs";
import { context, draft, fakes, job, renderWith, type Fakes } from "../test/fakes";
import { Tech } from "./Tech";

const ravi = (over: Partial<UserAccount> = {}): UserAccount => ({
  id: "T-17",
  org_id: "ORG",
  email: "ravi@x.demo",
  name: "Ravi",
  phone: null,
  role: "technician",
  status: "active",
  language: "en",
  van_warehouse_id: "V-17",
  depot_warehouse_id: null,
  default_tech_cap_paise: 300000,
  employee_code: null,
  territory: null,
  approval_limit_paise: null,
  region: null,
  notify_email: null,
  ...over,
});

// The Roman words are tested below; the native script has its own tests at the end of the file.
beforeEach(() => {
  markFirstRunDone("T-17");
  setPrefs({ script: "roman" });
});

afterEach(() => {
  localStorage.clear();
  resetPrefsCache();
  vi.restoreAllMocks();
  Reflect.deleteProperty(navigator, "vibrate");
  Reflect.deleteProperty(navigator, "wakeLock");
});

const start = () => userEvent.click(screen.getByRole("button", { name: "START" }));

async function startJob(fake: Fakes) {
  await screen.findByRole("button", { name: "START" });
  await start();
  await screen.findByRole("heading", { level: 1, name: "Aurora Mall" });
  return fake;
}

const reading = (state = "opened") =>
  draft({
    phase: "READING_BACK",
    confirmation: {
      state,
      version: 2,
      canonical_hash: "0123456789abcdef0123",
      readback_text: "Final: authorise 3 kg gas.",
      expires_at: new Date(Date.now() + 30000).toISOString(),
    },
  });

describe("Tech home", () => {
  it("shows one open job as one big card with a full width start", async () => {
    renderWith(fakes(), <Tech />);
    expect(await screen.findByRole("heading", { name: "Today's jobs" })).toBeInTheDocument();
    expect(screen.getByText("Aurora Mall")).toBeInTheDocument();
    expect(screen.getByText(/Job WO-4412/)).toBeInTheDocument();
    expect(screen.getAllByRole("button", { name: "START" })).toHaveLength(1);
  });

  it("starts the voice session for that job with one tap", async () => {
    const fake = fakes();
    renderWith(fake, <Tech />);
    await startJob(fake);
    expect(fake.voice.start).toHaveBeenCalledTimes(1);
  });

  it("shows several open jobs as cards, with no start and no automatic choice", async () => {
    const fake = fakes({
      jobs: [
        job(),
        job({ work_order_id: "WO-4420", client_name: "Sunrise Hospital", draft_id: null }),
      ],
    });
    renderWith(fake, <Tech />);
    await screen.findByText("Sunrise Hospital");
    expect(screen.queryByRole("button", { name: "START" })).not.toBeInTheDocument();
    expect(fake.api.getDraft).not.toHaveBeenCalled();
    await userEvent.click(screen.getByRole("button", { name: /Sunrise Hospital/ }));
    expect(
      await screen.findByRole("heading", { level: 1, name: "Sunrise Hospital" }),
    ).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "START" })).toBeInTheDocument();
  });

  it("puts finished jobs under a fold and tells the technician when none is open", async () => {
    const fake = fakes({
      jobs: [job({ status: "authorised", phase: "COMMITTED" })],
    });
    renderWith(fake, <Tech />);
    expect(await screen.findByText("No job right now")).toBeInTheDocument();
    expect(screen.getByText("Past jobs (1)")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "START" })).not.toBeInTheDocument();
  });

  it("opens an open job by itself when it needs the technician", async () => {
    const fake = fakes({ jobs: [job({ phase: "READING_BACK" })], draft: reading() });
    renderWith(fake, <Tech />);
    expect(await screen.findByRole("button", { name: "CONFIRM" })).toBeInTheDocument();
  });

  it("does not open a job by itself while it is only being drafted", async () => {
    renderWith(fakes({ jobs: [job({ phase: "DRAFTING" })] }), <Tech />);
    expect(await screen.findByRole("heading", { name: "Today's jobs" })).toBeInTheDocument();
    expect(
      screen.queryByRole("heading", { level: 1, name: "Aurora Mall" }),
    ).not.toBeInTheDocument();
  });

  it("shows plain status words, never a phase name or a version", async () => {
    renderWith(
      fakes({
        jobs: [
          job({ phase: "AWAITING_APPROVAL", draft_version: 5 }),
          job({ work_order_id: "WO-4420", draft_id: null }),
        ],
      }),
      <Tech />,
    );
    await screen.findByText(/Waiting for the manager/);
    expect(document.body.textContent).not.toMatch(/AWAITING|v5|Version/);
  });

  it("returns to the job list with the back button and stops the voice", async () => {
    const fake = fakes();
    renderWith(fake, <Tech />);
    await startJob(fake);
    await userEvent.click(screen.getByRole("button", { name: "Back to jobs" }));
    expect(fake.voice.stop).toHaveBeenCalled();
    expect(await screen.findByRole("heading", { name: "Today's jobs" })).toBeInTheDocument();
  });
});

describe("Tech job states", () => {
  it("shows the basket in kilos and whole rupees with no version, hash or part id", async () => {
    const fake = fakes();
    renderWith(fake, <Tech />);
    await startJob(fake);
    expect(await screen.findByText("R410A refrigerant gas")).toBeInTheDocument();
    expect(screen.getByText("3 kg")).toBeInTheDocument();
    expect(screen.getByText(/Customer pays ₹9,600/)).toBeInTheDocument();
    expect(screen.getByText("Customer total ₹9,600")).toBeInTheDocument();
    expect(document.body.textContent).not.toMatch(/RF-410A|Version|hash|01234567|3000 g|\.00/);
  });

  it("names the source as van or depot from the job's stock", async () => {
    const withSource = draft({
      lines: [{ ...draft().lines[0]!, warehouse_id: "V-17" }],
    });
    const fake = fakes({ draft: withSource });
    renderWith(fake, <Tech />);
    await startJob(fake);
    expect(await screen.findByText(/from van/)).toBeInTheDocument();
    expect(document.body.textContent).not.toContain("V-17");
  });

  it("uses the comfortable density and shows the live microphone level", async () => {
    const fake = fakes({ jobs: [job({ draft_id: null, draft_version: null, phase: "IDLE" })] });
    const { container } = renderWith(fake, <Tech />);
    await startJob(fake);
    expect(container.querySelector(".app-shell-phone")).toHaveClass("density-comfortable");
    expect(container.querySelector(".live-band .live-state")).not.toBeNull();
  });

  it("asks the technician to speak when there is no draft yet", async () => {
    const fake = fakes({ jobs: [job({ draft_id: null, draft_version: null, phase: "IDLE" })] });
    renderWith(fake, <Tech />);
    await startJob(fake);
    expect(screen.getByRole("heading", { name: "Speak" })).toBeInTheDocument();
    expect(screen.getByText("Nothing written yet")).toBeInTheDocument();
  });

  it("shows the waiting screen with fixed reasons and a timer when the manager is asked", async () => {
    const waiting = draft({
      phase: "AWAITING_APPROVAL",
      findings: [
        { rule: "R08", severity: "warn", code: "TECH_CAP_EXCEEDED", message: "model text" },
        { rule: "R04", severity: "warn", code: "REPEAT_REPAIR", message: "PT-01 was replaced" },
      ],
    });
    const fake = fakes({ draft: waiting });
    renderWith(fake, <Tech />);
    await startJob(fake);
    expect(await screen.findByText("The manager is looking")).toBeInTheDocument();
    expect(screen.getByText("The charge is more than your limit.")).toBeInTheDocument();
    expect(screen.getByText("This part was replaced recently.")).toBeInTheDocument();
    // The stopwatch is in the state strip, and once more for screen readers on the waiting card.
    expect(screen.getAllByText("0:00")).toHaveLength(2);
    expect(screen.queryByText(/model text|PT-01/)).not.toBeInTheDocument();
    expect(screen.getByText("Needs your manager")).toBeInTheDocument();
    expect(screen.getByText("Asked: your manager")).toBeInTheDocument();
  });

  it("says it is not sure and marks the number when the server asks to clarify", async () => {
    const fake = fakes();
    renderWith(fake, <Tech />);
    await startJob(fake);
    fake.voiceDispatch({ type: "open" });
    expect(screen.queryByText("Not sure I heard that")).not.toBeInTheDocument();
    fake.voiceDispatch({
      type: "server",
      message: {
        type: "refusal",
        code: "CLARIFY",
        tool: "apply_draft_patch",
        heard: "25 kilo gas",
      },
    });
    expect(await screen.findByText("Not sure I heard that")).toBeInTheDocument();
    expect(screen.getByText("25").tagName).toBe("B");
    expect(screen.queryByText("gas")).toBeNull();
    fake.voiceDispatch({
      type: "server",
      message: { type: "transcript", role: "user", text: "2.5 kilo", finished: true },
    });
    await waitFor(() => expect(screen.queryByText("Not sure I heard that")).toBeNull());
  });

  it("shows a plain banner for a stale or out of stock refusal, and nothing for others", async () => {
    const fake = fakes();
    renderWith(fake, <Tech />);
    await startJob(fake);
    fake.voiceDispatch({ type: "open" });
    fake.voiceDispatch({
      type: "server",
      message: { type: "refusal", code: "INSUFFICIENT_STOCK", tool: "validate_draft", heard: "" },
    });
    expect(await screen.findByText("There is not enough in stock for that.")).toBeInTheDocument();
    fake.voiceDispatch({
      type: "server",
      message: { type: "refusal", code: "FORBIDDEN", tool: "validate_draft", heard: "" },
    });
    await waitFor(() =>
      expect(screen.queryByText("There is not enough in stock for that.")).toBeNull(),
    );
    expect(screen.queryByText("Not sure I heard that")).toBeNull();
  });

  it("shows the stale banner in Hinglish", async () => {
    const fake = fakes();
    renderWith(fake, <Tech user={ravi({ language: "hi-en" })} />);
    await userEvent.click(await screen.findByRole("button", { name: "SHURU" }));
    await screen.findByRole("heading", { level: 1, name: "Aurora Mall" });
    fake.voiceDispatch({
      type: "server",
      message: { type: "refusal", code: "STALE_VERSION", tool: "apply_draft_patch", heard: "" },
    });
    expect(await screen.findByText(/order badal gaya/)).toBeInTheDocument();
  });

  it("shows the voided approval and the new request after a correction", async () => {
    const voided = draft({
      phase: "AWAITING_APPROVAL",
      approvals: [
        {
          version: 1,
          canonical_hash: "a",
          decision: "approved",
          superseded: true,
          manager_id: "M-03",
          decided_at: "2026-12-03T10:00:00Z",
        },
      ],
    });
    const fake = fakes({ draft: voided });
    renderWith(fake, <Tech />);
    await startJob(fake);
    expect(await screen.findByText("Approval changed")).toBeInTheDocument();
    expect(
      screen.getByText("The old approval no longer counts. A new one was sent."),
    ).toBeInTheDocument();
    expect(screen.getByText("The manager is looking")).toBeInTheDocument();
  });

  it("tells the technician when the manager said no, and offers the way on", async () => {
    const rejected = draft({
      approvals: [
        {
          version: 2,
          canonical_hash: "a",
          decision: "rejected",
          superseded: false,
          manager_id: "M-03",
          decided_at: "2026-12-03T10:00:00Z",
        },
      ],
    });
    const fake = fakes({ draft: rejected });
    renderWith(fake, <Tech />);
    await startJob(fake);
    expect(
      await screen.findByRole("heading", { name: /^The manager said no/ }),
    ).toBeInTheDocument();
    expect(screen.getByText(/Change the order by voice/)).toBeInTheDocument();
  });

  it("shows the manager's note with the no, and nothing extra without one", async () => {
    const withNote = draft({
      approvals: [
        {
          version: 2,
          canonical_hash: "a",
          decision: "rejected",
          superseded: false,
          manager_id: "M-03",
          decided_at: "2026-12-03T10:00:00Z",
          note: "Use the covered part first",
        },
      ],
    });
    const fake = fakes({ draft: withNote });
    renderWith(fake, <Tech />);
    await startJob(fake);
    expect(await screen.findByText("Use the covered part first")).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: /^The manager said no/ })).toBeInTheDocument();
  });

  it("shows the decision screen with the confirm button inside the pinned bar", async () => {
    const fake = fakes({ draft: reading("armed") });
    renderWith(fake, <Tech />);
    await startJob(fake);
    const confirm = await screen.findByRole("button", { name: "CONFIRM" });
    expect(confirm.closest(".action-bar")).not.toBeNull();
    expect(screen.getByText(/YES CONFIRM/)).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Listen and look" })).toBeInTheDocument();
  });

  it("confirms by tap with the version and hash, which the screen never shows", async () => {
    const fake = fakes({ draft: reading() });
    renderWith(fake, <Tech />);
    await startJob(fake);
    await userEvent.click(await screen.findByRole("button", { name: "CONFIRM" }));
    expect(fake.api.confirm).toHaveBeenCalledWith("D-1", {
      version: 2,
      hash: "0123456789abcdef0123",
    });
    expect(document.body.textContent).not.toMatch(/0123456789/);
  });

  it("shows a cancellation read-back with a red cancel button and money coming off", async () => {
    const view = reading();
    view.kind = "cancel";
    const fake = fakes({ draft: view });
    renderWith(fake, <Tech />);
    await startJob(fake);
    expect(await screen.findByRole("button", { name: "CANCEL" })).toHaveClass("stop");
    expect(screen.getAllByText(/Customer's ₹9,600 comes off/).length).toBeGreaterThan(0);
    expect(screen.queryByText(/Customer pays/)).not.toBeInTheDocument();
  });

  it("shows the saved screen without internals and opens the details on one tap", async () => {
    const fake = fakes({
      jobs: [job({ phase: "COMMITTED" })],
      draft: draft({ phase: "COMMITTED", status: "committed" }),
    });
    fake.api.listJobs.mockResolvedValue([job({ phase: "READING_BACK" })]);
    fake.api.getDraft.mockResolvedValue(reading());
    renderWith(fake, <Tech />);
    await screen.findByRole("button", { name: "CONFIRM" });
    fake.api.listJobs.mockResolvedValue([job({ status: "authorised", phase: "COMMITTED" })]);
    fake.api.getDraft.mockResolvedValue(draft({ phase: "COMMITTED", status: "committed" }));
    fake.emit({ event: "commit.done", work_order_id: "WO-4412" });
    expect(await screen.findByText("Order saved")).toBeInTheDocument();
    expect(await screen.findByText("Office update is on its way")).toBeInTheDocument();
    expect(screen.getByText(/The repair is not finished yet/)).toBeInTheDocument();
    expect(screen.getByRole("heading", { level: 1, name: "Aurora Mall" })).toBeInTheDocument();
    expect(document.body.textContent).not.toMatch(/OP-D-1|Version|hash/);
    await userEvent.click(screen.getByRole("button", { name: "Details" }));
    const dialog = await screen.findByRole("dialog", { name: "Saved details" });
    const reference = within(dialog).getByText("Technical reference").closest("details")!;
    expect(reference).not.toHaveAttribute("open");
    await userEvent.click(within(dialog).getByText("Technical reference"));
    expect(within(dialog).getByText("OP-D-1")).toBeInTheDocument();
    expect(await within(dialog).findByText("Nothing recorded yet.")).toBeInTheDocument();
    expect(fake.api.getJobTimeline).toHaveBeenCalledWith("WO-4412", "internal");
    await userEvent.keyboard("{Escape}");
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  });

  it("shows a saved cancellation as money off, and says what stays", async () => {
    const view = draft({ phase: "COMMITTED", status: "committed", kind: "cancel" });
    const fake = fakes({ jobs: [job({ status: "authorised", phase: "COMMITTED" })], draft: view });
    fake.api.getJob.mockResolvedValue({
      ...context(),
      status: "authorised",
      source_operation_id: "OP-AUTH-1",
      reservation_lines: [
        {
          reservation_id: "R1",
          original_operation_id: "OP-AUTH-1",
          original_line_no: 2,
          part_id: "PT-01",
          name: "Pressure transducer",
          unit: "pc" as const,
          warehouse_id: "V-17",
          qty: 1,
          remaining_qty: 1,
          issued_qty: 0,
          dispatched_qty: 0,
          reserve: true,
          rate_paise: 100,
          billable: false,
        },
      ],
    });
    renderWith(fake, <Tech />);
    await userEvent.click(await screen.findByText("Past jobs (1)"));
    await userEvent.click(screen.getByRole("button", { name: /Aurora Mall/ }));
    expect(await screen.findByText("Cancelled")).toBeInTheDocument();
    expect(screen.getByText(/Customer's ₹9,600 comes off/)).toBeInTheDocument();
    expect(await screen.findByText("Pressure transducer stays")).toBeInTheDocument();
  });

  it("reloads the draft when an event arrives, and not for a sample event", async () => {
    const fake = fakes();
    renderWith(fake, <Tech />);
    await startJob(fake);
    await screen.findByText("3 kg");
    expect(fake.api.getDraft).toHaveBeenCalledTimes(1);

    const changed = draft({ version: 3 });
    changed.lines = [{ ...changed.lines[0]!, qty: 2500, amount_paise: 800000 }];
    fake.api.getDraft.mockResolvedValue(changed);
    fake.emit({ event: "latency.sample" });
    expect(fake.api.getDraft).toHaveBeenCalledTimes(1);

    fake.emit({ event: "draft.patched", work_order_id: "WO-4412", version: 3 });
    expect(await screen.findByText("2.5 kg")).toBeInTheDocument();
  });

  it("says the read-back stopped and still shows what changed when an order changes during it", async () => {
    // Its own draft id, so a draft cached by an earlier test cannot stand in for this one.
    const open = { ...reading("armed"), draft_id: "D-stopped" };
    const fake = fakes({ draft: open });
    renderWith(fake, <Tech />);
    await startJob(fake);
    await screen.findByRole("button", { name: "CONFIRM" });

    const changed = draft({ version: 3, draft_id: "D-stopped" });
    changed.lines = [{ ...changed.lines[0]!, qty: 2500, amount_paise: 800000 }];
    fake.api.getDraft.mockResolvedValue(changed);
    fake.emit({ event: "draft.patched", work_order_id: "WO-4412", version: 3 });

    expect(await screen.findByText("Read-back stopped", {}, { timeout: 4000 })).toBeInTheDocument();
    expect(screen.getByText(/changed to version 3/)).toBeInTheDocument();
    expect(await screen.findByTestId("change-strip", {}, { timeout: 4000 })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "CONFIRM" })).toBeNull();
  });

  it("reloads state on resync", async () => {
    const fake = fakes();
    renderWith(fake, <Tech />);
    await screen.findByRole("button", { name: "START" });
    fake.resync();
    await screen.findByRole("button", { name: "START" });
    expect(fake.api.listJobs).toHaveBeenCalledTimes(2);
  });
});

describe("Tech voice", () => {
  it("shows the microphone state in the header", async () => {
    const fake = fakes();
    renderWith(fake, <Tech />);
    await startJob(fake);
    fake.voiceDispatch({ type: "open" });
    expect(await screen.findByText("Listening")).toBeInTheDocument();
    fake.voiceDispatch({ type: "playback_started" });
    expect(screen.getByText("Speaking")).toBeInTheDocument();
    fake.voiceDispatch({ type: "barge_in" });
    expect(screen.queryByText("Speaking")).not.toBeInTheDocument();
    expect(screen.getByText("Listening")).toBeInTheDocument();
  });

  it("stops the session with the stop button", async () => {
    const fake = fakes();
    renderWith(fake, <Tech />);
    await startJob(fake);
    fake.voiceDispatch({ type: "open" });
    await userEvent.click(await screen.findByRole("button", { name: "STOP" }));
    expect(fake.voice.stop).toHaveBeenCalled();
    expect(await screen.findByRole("button", { name: "START" })).toBeInTheDocument();
  });

  it("holds to talk in a noisy place with one ptt_start and one ptt_stop", async () => {
    localStorage.setItem("fieldsure.prefs", JSON.stringify({ noisyPlace: true, micMode: "ptt" }));
    resetPrefsCache();
    const fake = fakes();
    renderWith(fake, <Tech />);
    await startJob(fake);
    fake.voiceDispatch({ type: "open" });
    expect(fake.voice.setMode).toHaveBeenCalledWith("ptt");
    fake.voiceDispatch({ type: "mode", mode: "ptt" });
    const button = await screen.findByRole("button", { name: "HOLD AND SPEAK" });
    // Every clock read moves 500 ms on, so the press lasts longer than a tap.
    let clock = 0;
    vi.spyOn(Date, "now").mockImplementation(() => (clock += 500));
    await userEvent.pointer([{ keys: "[MouseLeft>]", target: button }, { keys: "[/MouseLeft]" }]);
    expect(fake.voice.pttDown).toHaveBeenCalledTimes(1);
    expect(fake.voice.pttUp).toHaveBeenCalledTimes(1);
  });

  it("taps to talk and taps again to send, with the same two messages", async () => {
    const fake = fakes();
    renderWith(fake, <Tech />);
    await startJob(fake);
    fake.voiceDispatch({ type: "open" });
    fake.voiceDispatch({ type: "mode", mode: "ptt" });
    await userEvent.click(await screen.findByRole("button", { name: "HOLD AND SPEAK" }));
    expect(fake.voice.pttDown).toHaveBeenCalledTimes(1);
    expect(fake.voice.pttUp).not.toHaveBeenCalled();
    const send = await screen.findByRole("button", { name: "TAP TO SEND" });
    await userEvent.click(send);
    expect(fake.voice.pttDown).toHaveBeenCalledTimes(1);
    expect(fake.voice.pttUp).toHaveBeenCalledTimes(1);
    expect(await screen.findByRole("button", { name: "HOLD AND SPEAK" })).toBeInTheDocument();
  });

  it("cancels a short push-to-talk gesture without latching the microphone", async () => {
    const fake = fakes();
    renderWith(fake, <Tech />);
    await startJob(fake);
    fake.voiceDispatch({ type: "open" });
    fake.voiceDispatch({ type: "mode", mode: "ptt" });
    const button = await screen.findByRole("button", { name: "HOLD AND SPEAK" });
    fireEvent.pointerDown(button);
    fireEvent.pointerCancel(button);
    expect(fake.voice.pttDown).toHaveBeenCalledTimes(1);
    expect(fake.voice.pttUp).toHaveBeenCalledTimes(1);
    expect(screen.queryByRole("button", { name: "TAP TO SEND" })).not.toBeInTheDocument();
  });

  it("shows switching and hides push-to-talk until the new mic mode is acknowledged", async () => {
    const fake = fakes();
    renderWith(fake, <Tech />);
    await startJob(fake);
    fake.voiceDispatch({ type: "open" });
    fake.voiceDispatch({ type: "mode", mode: "ptt" });
    fake.voiceDispatch({ type: "mode_pending", pending: true });
    expect(await screen.findByText(/Switching microphone mode/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "HOLD AND SPEAK" })).not.toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "STOP" }));
    expect(fake.voice.stop).toHaveBeenCalled();
  });

  it("applies a microphone mode change while voice is connecting", async () => {
    const fake = fakes();
    renderWith(fake, <Tech user={ravi()} />);
    await startJob(fake);
    fake.voiceDispatch({ type: "connecting" });
    await userEvent.click(screen.getByRole("button", { name: /Profile: Ravi/ }));
    await userEvent.click(screen.getByRole("menuitem", { name: "Language and device settings" }));
    await userEvent.click(screen.getByRole("button", { name: "Push to talk" }));
    expect(fake.voice.setMode).toHaveBeenLastCalledWith("ptt");
  });

  it("changes mode only when the technician selects push to talk", async () => {
    const fake = fakes();
    renderWith(fake, <Tech user={ravi()} />);
    await startJob(fake);
    fake.voiceDispatch({ type: "open" });
    await userEvent.click(screen.getByRole("button", { name: /Profile: Ravi/ }));
    await userEvent.click(screen.getByRole("menuitem", { name: "Language and device settings" }));
    expect(fake.voice.setMode).not.toHaveBeenCalledWith("ptt");
    await userEvent.click(screen.getByRole("button", { name: "Push to talk" }));
    expect(fake.voice.setMode).toHaveBeenLastCalledWith("ptt");
    await userEvent.click(screen.getByRole("button", { name: "Hands-free listening" }));
    expect(fake.voice.setMode).toHaveBeenLastCalledWith("listening");
  });

  it("asks the technician to use the button when voice confirmation fails", async () => {
    const fake = fakes();
    renderWith(fake, <Tech />);
    await startJob(fake);
    fake.voiceDispatch({ type: "open" });
    expect(screen.queryByRole("button", { name: "CONFIRM" })).not.toBeInTheDocument();
    fake.voiceDispatch({
      type: "server",
      message: { type: "show_tap", reason: "readback_failed" },
    });
    expect(await screen.findByText("Voice is not working. Press the button.")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "CONFIRM" })).not.toBeInTheDocument();
  });

  it("shows how fast the agent replied, and nothing before the first reply", async () => {
    const fake = fakes();
    renderWith(fake, <Tech />);
    await startJob(fake);
    fake.voiceDispatch({ type: "open" });
    expect(screen.queryByLabelText(/Replied in/)).not.toBeInTheDocument();
    fake.voiceDispatch({ type: "server", message: { type: "latency", ms: 1840 } });
    expect(await screen.findByLabelText("Replied in 1.8 s")).toHaveTextContent("1.8 s");
  });

  it("stops the voice session when leaving the screen", async () => {
    const fake = fakes();
    const { unmount } = renderWith(fake, <Tech />);
    await startJob(fake);
    unmount();
    expect(fake.voice.stop).toHaveBeenCalled();
  });

  it("shows the last words heard and said", async () => {
    const fake = fakes();
    renderWith(fake, <Tech />);
    await startJob(fake);
    fake.voiceDispatch({
      type: "server",
      message: { type: "transcript", role: "user", text: "do sensor badlo", finished: true },
    });
    const heard = await screen.findByRole("region", { name: "What I heard" });
    expect(within(heard).getByText(/do sensor badlo/)).toBeInTheDocument();
  });

  it("shows a clear banner while reconnecting and the backoff keeps the same job", async () => {
    const fake = fakes();
    renderWith(fake, <Tech />);
    await startJob(fake);
    fake.voiceDispatch({ type: "open" });
    fake.voiceDispatch({ type: "closed" });
    expect(await screen.findByText("Trying again. Your work is saved.")).toBeInTheDocument();
    expect(screen.getByText("Reconnecting")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "STOP" })).toBeInTheDocument();
    fake.voiceDispatch({ type: "open" });
    expect(screen.queryByText("Reconnecting")).not.toBeInTheDocument();
    expect(screen.queryByText("Trying again. Your work is saved.")).not.toBeInTheDocument();
  });

  it("offers one button when the tries ran out", async () => {
    const fake = fakes();
    renderWith(fake, <Tech />);
    await startJob(fake);
    fake.voiceDispatch({ type: "gave_up" });
    expect(await screen.findByText("Could not reconnect.")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "TRY AGAIN" }));
    expect(fake.voice.start).toHaveBeenCalledTimes(2);
  });

  it("says in the user's language why the microphone is off, never English from the voice layer", async () => {
    const fake = fakes();
    renderWith(fake, <Tech user={ravi({ language: "hi-en" })} />);
    await screen.findByRole("button", { name: "SHURU" });
    await userEvent.click(screen.getByRole("button", { name: "SHURU" }));
    fake.voiceDispatch({
      type: "closed",
      error: "Microphone permission was refused. Allow it in the browser and try again.",
      code: "permission",
    });
    expect(await screen.findByRole("alert")).toHaveTextContent("Mic band kiya hua hai.");
    expect(screen.queryByText(/permission was refused/)).not.toBeInTheDocument();
  });
});

describe("Tech languages and menu", () => {
  it("shows Hinglish words and marks the language on the text", async () => {
    const fake = fakes({
      jobs: [job({ phase: "AWAITING_APPROVAL" })],
      draft: draft({ phase: "AWAITING_APPROVAL" }),
    });
    const { container } = renderWith(fake, <Tech user={ravi({ language: "hi-en" })} />);
    expect((await screen.findAllByText("Manager dekh rahe hain")).length).toBeGreaterThan(0);
    expect(container.querySelector("[lang='hi-Latn']")).not.toBeNull();
  });

  it("shows Telugu-English words", async () => {
    renderWith(fakes(), <Tech user={ravi({ language: "te-en" })} />);
    expect(await screen.findByRole("heading", { name: "Ee roju pani" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "START CHEYYI" })).toBeInTheDocument();
    expect(screen.getByText("Namaskaram Ravi")).toBeInTheDocument();
  });

  it("changes the language through the profile and shows the new words", async () => {
    const fake = fakes();
    const onUserUpdated = vi.fn();
    fake.api.updatePreferences = vi.fn().mockResolvedValue(ravi({ language: "hi-en" }));
    renderWith(fake, <Tech user={ravi()} onUserUpdated={onUserUpdated} />);
    await userEvent.click(await screen.findByRole("button", { name: /Profile: Ravi/ }));
    await userEvent.click(screen.getByRole("menuitem", { name: "Language and device settings" }));
    await userEvent.click(screen.getByRole("button", { name: "हिन्दी" }));
    expect(fake.api.updatePreferences).toHaveBeenCalledWith({ language: "hi-en" });
    expect(onUserUpdated).toHaveBeenCalledWith(expect.objectContaining({ language: "hi-en" }));
  });

  it("asks before signing out", async () => {
    const onSignOut = vi.fn();
    renderWith(fakes(), <Tech user={ravi()} onSignOut={onSignOut} />);
    await userEvent.click(await screen.findByRole("button", { name: /Profile: Ravi/ }));
    await userEvent.click(screen.getByRole("menuitem", { name: "Language and device settings" }));
    await userEvent.click(screen.getByRole("button", { name: "Sign out" }));
    expect(onSignOut).not.toHaveBeenCalled();
    await userEvent.click(screen.getByRole("button", { name: "Stay" }));
    expect(onSignOut).not.toHaveBeenCalled();
    await userEvent.click(screen.getByRole("button", { name: "Sign out" }));
    await userEvent.click(
      within(screen.getByRole("alertdialog")).getByRole("button", { name: "Sign out" }),
    );
    expect(onSignOut).toHaveBeenCalledTimes(1);
  });

  it("keeps a focused profile setting while voice transcript updates arrive", async () => {
    const fake = fakes();
    renderWith(fake, <Tech user={ravi()} />);
    await startJob(fake);
    fake.voiceDispatch({ type: "open" });
    await userEvent.click(screen.getByRole("button", { name: /Profile: Ravi/ }));
    await userEvent.click(screen.getByRole("menuitem", { name: "Language and device settings" }));
    const sound = screen.getByRole("switch", { name: "Sounds" });
    await userEvent.click(sound);
    expect(sound).toHaveFocus();
    fake.voiceDispatch({
      type: "server",
      message: { type: "transcript", role: "user", text: "change valve", finished: false },
    });
    expect(sound).toHaveFocus();
    await userEvent.keyboard("{Escape}");
    expect(screen.getByRole("button", { name: /Profile: Ravi/ })).toHaveFocus();
  });

  async function openSettings() {
    const fake = fakes();
    fake.api.updatePreferences = vi.fn();
    renderWith(fake, <Tech user={ravi()} />);
    await userEvent.click(await screen.findByRole("button", { name: /Profile: Ravi/ }));
    await userEvent.click(screen.getByRole("menuitem", { name: "Language and device settings" }));
  }

  it("offers only settings that do something: no noisy place switch", async () => {
    await openSettings();
    expect(screen.queryByRole("switch", { name: /noisy/i })).not.toBeInTheDocument();
    expect(screen.getByRole("switch", { name: "Sounds" })).toBeInTheDocument();
    expect(screen.getByRole("switch", { name: "Bright sun" })).toBeInTheDocument();
  });

  it("hides the vibration switch where the phone cannot vibrate", async () => {
    await openSettings();
    expect(screen.queryByRole("switch", { name: /Vibration/ })).not.toBeInTheDocument();
  });

  it("shows the vibration switch, labelled for Android, where the phone can vibrate", async () => {
    Object.defineProperty(navigator, "vibrate", { value: vi.fn(), configurable: true });
    await openSettings();
    expect(screen.getByRole("switch", { name: "Vibration (Android only)" })).toBeInTheDocument();
  });

  it("says which settings follow the account and which follow the phone", async () => {
    await openSettings();
    expect(screen.getByText("These settings are for this phone.")).toBeInTheDocument();
    expect(screen.getByText("Language follows your account on every phone.")).toBeInTheDocument();
  });

  it("closes the menu with Escape", async () => {
    renderWith(fakes(), <Tech user={ravi()} />);
    await userEvent.click(await screen.findByRole("button", { name: /Profile: Ravi/ }));
    await userEvent.click(screen.getByRole("menuitem", { name: "Language and device settings" }));
    expect(
      screen.getByRole("dialog", { name: "Language and device settings" }),
    ).toBeInTheDocument();
    await userEvent.keyboard("{Escape}");
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  });
});

describe("Tech cues and wake lock", () => {
  function stubVibrate() {
    const vibrate = vi.fn().mockReturnValue(true);
    Object.defineProperty(navigator, "vibrate", { value: vibrate, configurable: true });
    return vibrate;
  }

  it("vibrates when the manager answers, and not when the page first opens in that state", async () => {
    const vibrate = stubVibrate();
    const fake = fakes({
      jobs: [job({ phase: "AWAITING_APPROVAL" })],
      draft: draft({ phase: "AWAITING_APPROVAL" }),
    });
    renderWith(fake, <Tech />);
    await screen.findByText("The manager is looking");
    expect(vibrate).not.toHaveBeenCalled();
    fake.api.listJobs.mockResolvedValue([job({ phase: "READING_BACK" })]);
    fake.api.getDraft.mockResolvedValue(reading());
    fake.emit({ event: "approval.decided", work_order_id: "WO-4412" });
    await screen.findByRole("button", { name: "CONFIRM" });
    expect(vibrate).toHaveBeenCalledWith([60, 80, 60]);
    expect(vibrate).toHaveBeenCalledTimes(1);
  });

  it("stays quiet when vibration is switched off", async () => {
    const vibrate = stubVibrate();
    localStorage.setItem("fieldsure.prefs", JSON.stringify({ vibration: false, sound: false }));
    resetPrefsCache();
    const fake = fakes({
      jobs: [job({ phase: "AWAITING_APPROVAL" })],
      draft: draft({ phase: "AWAITING_APPROVAL" }),
    });
    renderWith(fake, <Tech />);
    await screen.findByText("The manager is looking");
    fake.api.listJobs.mockResolvedValue([job({ phase: "READING_BACK" })]);
    fake.api.getDraft.mockResolvedValue(reading());
    fake.emit({ event: "approval.decided", work_order_id: "WO-4412" });
    await screen.findByRole("button", { name: "CONFIRM" });
    expect(vibrate).not.toHaveBeenCalled();
  });

  it("holds a screen wake lock while a session is open and gives it back on stop", async () => {
    const release = vi.fn().mockResolvedValue(undefined);
    const request = vi.fn().mockResolvedValue({ release, addEventListener: vi.fn() });
    Object.defineProperty(navigator, "wakeLock", { value: { request }, configurable: true });
    const fake = fakes();
    renderWith(fake, <Tech />);
    await startJob(fake);
    expect(request).not.toHaveBeenCalled();
    fake.voiceDispatch({ type: "open" });
    await act(async () => {});
    expect(request).toHaveBeenCalledWith("screen");
    await userEvent.click(await screen.findByRole("button", { name: "STOP" }));
    expect(release).toHaveBeenCalled();
  });

  it("works with no vibrate and no wake lock at all", async () => {
    const fake = fakes();
    renderWith(fake, <Tech />);
    await startJob(fake);
    fake.voiceDispatch({ type: "open" });
    expect(await screen.findByText("Listening")).toBeInTheDocument();
  });
});

describe("Tech home loading and failure", () => {
  it("shows a retry when the job list cannot load", async () => {
    const fake = fakes();
    fake.api.listJobs.mockRejectedValue(new Error("down"));
    renderWith(fake, <Tech />);
    expect(await screen.findByText("Jobs did not load.")).toBeInTheDocument();
    fake.api.listJobs.mockResolvedValue([job()]);
    await userEvent.click(screen.getByRole("button", { name: "TRY AGAIN" }));
    expect(await screen.findByText("Aurora Mall")).toBeInTheDocument();
  });
});

describe("Tech failure paths", () => {
  const control = (action: "pause" | "end") =>
    ({ type: "server", message: { type: "session_control", action } }) as const;

  it("shows the paused state and resumes with one tap", async () => {
    const fake = fakes();
    renderWith(fake, <Tech />);
    await startJob(fake);
    fake.voiceDispatch({ type: "open" });
    fake.voiceDispatch(control("pause"));
    expect(await screen.findByText("Paused")).toBeInTheDocument();
    expect(screen.getByText("The microphone is off. Your draft is kept.")).toBeInTheDocument();
    expect(fake.voice.start).toHaveBeenCalledTimes(1);
    await userEvent.click(screen.getByRole("button", { name: "TAP TO RESUME" }));
    expect(fake.voice.start).toHaveBeenCalledTimes(2);
  });

  it("shows an ended session with START, not the resume wording", async () => {
    const fake = fakes();
    renderWith(fake, <Tech />);
    await startJob(fake);
    fake.voiceDispatch(control("end"));
    expect(await screen.findByText("Voice session ended")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "TAP TO RESUME" })).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "START" })).toBeInTheDocument();
  });

  it("explains a blocked microphone and says the work is saved", async () => {
    const fake = fakes();
    renderWith(fake, <Tech />);
    await startJob(fake);
    fake.voiceDispatch({ type: "closed", error: "x", code: "permission" });
    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("Microphone is blocked");
    expect(alert).toHaveTextContent("Your work is saved.");
    expect(screen.getByRole("button", { name: "START" })).toBeInTheDocument();
  });

  it("retries a lost microphone, then explains it when the tries run out", async () => {
    const fake = fakes();
    renderWith(fake, <Tech />);
    await startJob(fake);
    fake.voiceDispatch({ type: "closed", error: "x", code: "mic_lost" });
    expect(await screen.findByText("Reconnecting")).toBeInTheDocument();
    fake.voiceDispatch({ type: "gave_up" });
    expect(await screen.findByRole("alert")).toHaveTextContent("Microphone stopped");
  });

  it("says the tries ran out, with the same work-is-saved line", async () => {
    const fake = fakes();
    renderWith(fake, <Tech />);
    await startJob(fake);
    fake.voiceDispatch({ type: "gave_up" });
    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("Could not reconnect.");
    expect(alert).toHaveTextContent("Your work is saved.");
  });

  it("shows the no-network banner and takes it away when the network returns", async () => {
    const fake = fakes();
    renderWith(fake, <Tech />);
    await startJob(fake);
    Object.defineProperty(navigator, "onLine", { value: false, configurable: true });
    act(() => void window.dispatchEvent(new Event("offline")));
    expect(await screen.findByText("No network. Your work is safe.")).toBeInTheDocument();
    Object.defineProperty(navigator, "onLine", { value: true, configurable: true });
    act(() => void window.dispatchEvent(new Event("online")));
    expect(screen.queryByText("No network. Your work is safe.")).not.toBeInTheDocument();
  });

  it("keeps a waiting card with the reason when the manager has not answered, and offers another job", async () => {
    const fake = fakes({
      jobs: [job({ phase: "AWAITING_APPROVAL" })],
      draft: draft({
        phase: "AWAITING_APPROVAL",
        findings: [{ rule: "R04", severity: "warn", code: "REPEAT_REPAIR", message: "x" }],
      }),
    });
    renderWith(fake, <Tech />);
    expect(await screen.findByText("This part was replaced recently.")).toBeInTheDocument();
    expect(screen.getByText("Needs your manager")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Other job" }));
    expect(await screen.findByRole("heading", { name: "Needs you now" })).toBeInTheDocument();
  });

  it("shows why the server blocked a step", async () => {
    const fake = fakes();
    renderWith(fake, <Tech />);
    await startJob(fake);
    fake.voiceDispatch({
      type: "server",
      message: { type: "refusal", code: "INSUFFICIENT_STOCK", tool: "patch_draft", heard: "" },
    });
    expect(await screen.findByText("There is not enough in stock for that.")).toBeInTheDocument();
    expect(screen.getByText("Not allowed")).toBeInTheDocument();
  });
});

describe("Tech in native script", () => {
  beforeEach(() => setPrefs({ script: "native" }));

  it("writes the home in Devanagari and marks it as Hindi", async () => {
    const { container } = renderWith(fakes(), <Tech user={ravi({ language: "hi-en" })} />);
    expect(await screen.findByText("नमस्ते Ravi")).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "आज का काम" })).toBeInTheDocument();
    expect(container.querySelector("[lang='hi']")).not.toBeNull();
    expect(container.querySelector("[lang='hi-Latn']")).toBeNull();
    expect(screen.queryByText(/Namaste|Aaj ka kaam/)).toBeNull();
  });

  it("writes the home in Telugu script and marks it as Telugu", async () => {
    const { container } = renderWith(fakes(), <Tech user={ravi({ language: "te-en" })} />);
    expect(await screen.findByText("నమస్కారం Ravi")).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "ఈరోజు పనులు" })).toBeInTheDocument();
    expect(container.querySelector("[lang='te']")).not.toBeNull();
  });

  it("switches to Roman letters from the settings at once, and the server hears nothing", async () => {
    const fake = fakes();
    fake.api.updatePreferences = vi.fn();
    renderWith(fake, <Tech user={ravi({ language: "hi-en" })} />);
    await userEvent.click(await screen.findByRole("button", { name: /प्रोफ़ाइल: Ravi/ }));
    await userEvent.click(screen.getByRole("menuitem", { name: "भाषा और फ़ोन की सेटिंग" }));
    expect(screen.getByRole("button", { name: "हिन्दी अक्षर" })).toHaveAttribute(
      "aria-pressed",
      "true",
    );
    await userEvent.click(screen.getByRole("button", { name: "रोमन अक्षर" }));
    expect(await screen.findByText("Namaste Ravi")).toBeInTheDocument();
    expect(fake.api.updatePreferences).not.toHaveBeenCalled();
  });

  it("offers no script choice to an English user, who has only one form", async () => {
    renderWith(fakes(), <Tech user={ravi({ language: "en" })} />);
    await userEvent.click(await screen.findByRole("button", { name: /Profile: Ravi/ }));
    await userEvent.click(screen.getByRole("menuitem", { name: "Language and device settings" }));
    expect(screen.queryByText("Write the screens in")).toBeNull();
  });
});

describe("Tech speaking header and conversation", () => {
  const turn = (id: string, speaker: "user" | "model", text: string, minute: number) => ({
    id,
    speaker,
    text,
    created_at: new Date(2026, 11, 5, 10, minute).toISOString(),
  });
  const step = (seq: number, summary: string, minute: number) => ({
    seq,
    at: new Date(2026, 11, 5, 10, minute).toISOString(),
    kind: "human" as const,
    outcome: "info" as const,
    summary,
    code: null,
    reason: null,
    version: 1,
  });

  it("puts the progress, the state and the chat button in one dark block", async () => {
    const fake = fakes();
    renderWith(fake, <Tech user={ravi()} />);
    await startJob(fake);
    const head = document.querySelector(".job-head")!;
    expect(within(head as HTMLElement).getByText("Order · step 1 of 4")).toBeInTheDocument();
    expect(within(head as HTMLElement).getByText("next: Manager")).toBeInTheDocument();
    expect(head.querySelector(".live-state")).not.toBeNull();
    expect(
      within(head as HTMLElement).getByRole("button", { name: "Conversation, 0 messages" }),
    ).toBeInTheDocument();
  });

  it("keeps the old status sentence for screen readers only", async () => {
    const fake = fakes();
    renderWith(fake, <Tech user={ravi()} />);
    await startJob(fake);
    const line = await screen.findByTestId("where-am-i");
    expect(line).toHaveClass("visually-hidden");
  });

  it("shows when the request went to the manager, from the recorded step", async () => {
    const waiting = draft({ phase: "AWAITING_APPROVAL" });
    const fake = fakes({ draft: waiting });
    fake.api.getJobActions!.mockResolvedValue([
      step(1, "Asked the manager to approve version 2 because x", 42),
    ]);
    renderWith(fake, <Tech user={ravi()} />);
    await startJob(fake);
    expect(await screen.findByText("Manager · step 2 of 4")).toBeInTheDocument();
    expect(await screen.findByText("sent 10:42")).toBeInTheDocument();
  });

  it("opens the conversation from the strip with a time on every message and step", async () => {
    const fake = fakes();
    fake.api.getJobTurns = vi
      .fn()
      .mockResolvedValue([
        turn("1", "user", "do valve badlo", 41),
        turn("2", "model", "One valve.", 41),
      ]);
    fake.api.getJobActions!.mockResolvedValue([
      step(1, "Asked the manager to approve version 1", 42),
    ]);
    renderWith(fake, <Tech user={ravi()} />);
    await startJob(fake);
    await userEvent.click(await screen.findByRole("button", { name: "Conversation, 2 messages" }));
    const dialog = screen.getByRole("dialog", { name: "Conversation" });
    expect(within(dialog).getByText("You · 10:41")).toBeInTheDocument();
    expect(within(dialog).getByText("Vira · 10:41")).toBeInTheDocument();
    expect(within(dialog).getByText("10:42 · Sent to the manager")).toBeInTheDocument();
    expect(screen.queryByText(/Recent conversation/)).toBeNull();
    await userEvent.click(within(dialog).getByRole("button", { name: "Close" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  });

  it("shows the time the words were heard, taken when they arrived", async () => {
    const fake = fakes();
    renderWith(fake, <Tech user={ravi()} />);
    await startJob(fake);
    fake.voiceDispatch({ type: "open" });
    fake.voiceDispatch({
      type: "server",
      message: { type: "transcript", role: "user", text: "do valve badlo", finished: true },
      at: new Date(2026, 11, 5, 10, 42).getTime(),
    });
    const card = await screen.findByRole("region", { name: "What I heard" });
    expect(within(card).getByText(/10:42/)).toBeInTheDocument();
    expect(within(card).getByText(/do valve badlo/)).toBeInTheDocument();
  });

  it("shows one notice at a time and counts the rest", async () => {
    const fake = fakes();
    renderWith(fake, <Tech user={ravi()} />);
    await startJob(fake);
    fake.voiceDispatch({ type: "open" });
    fake.voiceDispatch({
      type: "server",
      message: { type: "refusal", code: "INSUFFICIENT_STOCK", tool: "validate_draft", heard: "" },
    });
    expect(await screen.findByText("There is not enough in stock for that.")).toBeInTheDocument();
    expect(screen.queryByText(/more message/)).toBeNull();
    fake.voiceDispatch({ type: "closed", error: "x", code: "permission" });
    // The microphone problem is more urgent, so it takes the slot and the stock refusal waits.
    expect(await screen.findByText("Microphone is blocked")).toBeInTheDocument();
    expect(screen.queryByText("There is not enough in stock for that.")).toBeNull();
    expect(screen.getByText("1 more message waiting")).toBeInTheDocument();
  });

  it("writes the header and the conversation button in Devanagari for a Hindi technician", async () => {
    setPrefs({ script: "native" });
    const fake = fakes();
    renderWith(fake, <Tech user={ravi({ language: "hi-en" })} />);
    await screen.findByText("नमस्ते Ravi");
    await userEvent.click(screen.getAllByText(/WO-4412|Aurora/)[0]!);
    expect(await screen.findByText("ऑर्डर · कदम 1 / 4")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "बातचीत, 0 संदेश" })).toBeInTheDocument();
  });
});

it("keeps the approved order visible and explains read-back recovery", async () => {
  const fake = fakes({ draft: draft({ phase: "APPROVED", confirmation: null }) });
  renderWith(fake, <Tech />);
  await startJob(fake);
  expect(await screen.findByRole("heading", { name: "The manager said yes" })).toBeVisible();
  expect(screen.getByText(/Start Vira, then say/)).toBeVisible();
  await fake.voiceDispatch({ type: "open" });
  expect(await screen.findByText(/To open confirmation again/)).toBeVisible();
  expect(screen.getByText("R410A refrigerant gas")).toBeVisible();
  expect(screen.queryByRole("button", { name: "CONFIRM" })).toBeNull();
});
