import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import { draft, fakes, job, renderWith } from "../test/fakes";
import { Tech } from "./Tech";

describe("Tech screen", () => {
  it("keeps the authorised job selected when another open job remains", async () => {
    const fake = fakes({ jobs: [job(), job({ work_order_id: "WO-4420", draft_id: null })] });
    renderWith(fake, <Tech />);
    await screen.findByText("RF-410A");
    fake.api.listJobs.mockResolvedValue([
      job({ status: "authorised", phase: "COMMITTED" }),
      job({ work_order_id: "WO-4420", draft_id: null }),
    ]);
    fake.api.getDraft.mockResolvedValue(draft({ phase: "COMMITTED", status: "committed" }));
    fake.emit({ event: "commit.done", work_order_id: "WO-4412" });
    expect(await screen.findByText(/The repair is not complete yet/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /WO-4412/ })).toHaveAttribute("aria-current", "true");
  });
  it("shows the job and its live draft with money in rupees, version and short hash", async () => {
    renderWith(fakes(), <Tech />);
    expect(await screen.findByText("RF-410A")).toBeInTheDocument();
    expect(screen.getAllByText("₹9,600.00")).toHaveLength(2);
    expect(screen.getByText("3000 g")).toBeInTheDocument();
    expect(screen.getByText("Customer pays", { selector: "td" })).toBeInTheDocument();
    expect(screen.getByText(/Version 2/)).toHaveTextContent("hash 01234567");
  });

  it("tells the technician when a manager review is pending", async () => {
    const fake = fakes({ draft: draft({ phase: "AWAITING_APPROVAL" }) });
    renderWith(fake, <Tech />);
    expect(await screen.findByText(/Manager review pending\. Nothing/)).toBeInTheDocument();
  });

  it("says there is no draft yet for a job without one", async () => {
    renderWith(
      fakes({ jobs: [job({ draft_id: null, draft_version: null, phase: "IDLE" })] }),
      <Tech />,
    );
    expect(await screen.findByText(/No draft yet\. Say what you need/)).toBeInTheDocument();
  });

  it("reloads the draft when an event arrives, and not for a sample event", async () => {
    const fake = fakes();
    renderWith(fake, <Tech />);
    await screen.findByText("RF-410A");
    expect(fake.api.getDraft).toHaveBeenCalledTimes(1);

    fake.api.getDraft.mockResolvedValue(draft({ version: 3 }));
    fake.emit({ event: "latency.sample" });
    expect(fake.api.getDraft).toHaveBeenCalledTimes(1);

    fake.emit({ event: "draft.patched", work_order_id: "WO-4412", version: 3 });
    expect(await screen.findByText(/Version 3/)).toBeInTheDocument();
  });

  it("reloads state on resync", async () => {
    const fake = fakes();
    renderWith(fake, <Tech />);
    await screen.findByText("RF-410A");
    fake.resync();
    await screen.findByText("RF-410A");
    expect(fake.api.listJobs).toHaveBeenCalledTimes(2);
  });

  it("starts the voice session and shows the microphone state", async () => {
    const fake = fakes();
    renderWith(fake, <Tech />);
    await screen.findByText("RF-410A");
    await userEvent.click(screen.getByRole("button", { name: "Start talking" }));
    expect(fake.voice.start).toHaveBeenCalled();

    fake.voiceDispatch({ type: "open" });
    expect(await screen.findByText("Listening")).toBeInTheDocument();
    fake.voiceDispatch({ type: "playback_started" });
    expect(screen.getByText("Speaking")).toBeInTheDocument();
    fake.voiceDispatch({ type: "barge_in" });
    expect(screen.getByText("Interrupted")).toBeInTheDocument();
  });

  it("holds to talk in push-to-talk mode", async () => {
    const fake = fakes();
    renderWith(fake, <Tech />);
    await screen.findByText("RF-410A");
    await userEvent.click(screen.getByRole("button", { name: "Start talking" }));
    fake.voiceDispatch({ type: "open" });
    await userEvent.click(screen.getByLabelText("Push to talk"));
    expect(fake.voice.setMode).toHaveBeenCalledWith("ptt");
    fake.voiceDispatch({ type: "mode", mode: "ptt" });

    const button = await screen.findByRole("button", { name: "Hold to talk" });
    await userEvent.pointer([{ keys: "[MouseLeft>]", target: button }, { keys: "[/MouseLeft]" }]);
    expect(fake.voice.pttDown).toHaveBeenCalled();
    expect(fake.voice.pttUp).toHaveBeenCalled();
  });

  it("asks the technician to review the server card when voice confirmation fails", async () => {
    const fake = fakes();
    renderWith(fake, <Tech />);
    await screen.findByText("RF-410A");
    await userEvent.click(screen.getByRole("button", { name: "Start talking" }));
    fake.voiceDispatch({ type: "open" });
    expect(screen.queryByRole("button", { name: /Confirm version/ })).not.toBeInTheDocument();

    fake.voiceDispatch({
      type: "server",
      message: { type: "show_tap", reason: "readback_failed" },
    });
    expect(await screen.findByText(/Review the server read-back card below/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Confirm version/ })).not.toBeInTheDocument();
  });

  it("stops the voice session when leaving the screen", async () => {
    const fake = fakes();
    const { unmount } = renderWith(fake, <Tech />);
    await screen.findByText("RF-410A");
    await userEvent.click(screen.getByRole("button", { name: "Start talking" }));
    unmount();
    expect(fake.voice.stop).toHaveBeenCalled();
  });

  it("shows the transcript", async () => {
    const fake = fakes();
    renderWith(fake, <Tech />);
    await screen.findByText("RF-410A");
    await userEvent.click(screen.getByRole("button", { name: "Start talking" }));
    fake.voiceDispatch({
      type: "server",
      message: { type: "transcript", role: "user", text: "do sensor badlo", finished: true },
    });
    const list = await screen.findByRole("list", { name: "Conversation" });
    expect(within(list).getByText(/do sensor badlo/)).toBeInTheDocument();
  });
});
