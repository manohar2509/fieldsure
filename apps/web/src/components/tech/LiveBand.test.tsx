import { act, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import { copyFor } from "../../core/copy";
import { micLevel } from "../../voice/micLevel";
import { initialVoiceState, type VoiceState } from "../../voice/voiceState";
import { LiveBand } from "./LiveBand";

const copy = copyFor("en");
const open: VoiceState = { ...initialVoiceState, connection: "open" };

afterEach(() => micLevel.reset());

function band(voice: VoiceState, over: { waiting?: boolean; readback?: boolean } = {}) {
  return render(
    <LiveBand
      voice={voice}
      copy={copy}
      waitingForManager={over.waiting ?? false}
      readback={over.readback ?? false}
      waitingSeconds={12}
    />,
  );
}

describe("LiveBand", () => {
  it("says listening while the microphone is open and quiet", () => {
    band(open);
    expect(screen.getByRole("status")).toHaveTextContent("Listening");
  });

  it("says hearing you only when the measured level is high", () => {
    micLevel.push(1);
    band(open);
    expect(screen.getByRole("status")).toHaveTextContent("Hearing you");
  });

  it("ignores a stale level when the microphone is not capturing", () => {
    micLevel.push(1);
    band(initialVoiceState);
    expect(screen.getByRole("status")).toHaveTextContent("Mic off");
  });

  it("follows the level as it changes", () => {
    band(open);
    expect(screen.getByRole("status")).toHaveTextContent("Listening");
    act(() => micLevel.push(1));
    expect(screen.getByRole("status")).toHaveTextContent("Hearing you");
  });

  it("shows the manager wait and keeps the seconds out of the live region", () => {
    band(open, { waiting: true });
    const status = screen.getByRole("status");
    expect(status).toHaveTextContent("Manager is looking");
    expect(screen.getByText("0:12")).toHaveAttribute("aria-hidden", "true");
  });

  it("the read-back beats a manager wait", () => {
    band(open, { waiting: true, readback: true });
    expect(screen.getByRole("status")).toHaveTextContent("haan confirm");
  });

  it("shows the reply time beside the state, only while connected", () => {
    const { rerender } = band({ ...open, latencyMs: 1234 });
    expect(screen.getByLabelText("Replied in 1.2 s")).toHaveTextContent("1.2 s");
    rerender(
      <LiveBand
        voice={{ ...initialVoiceState, latencyMs: 1234 }}
        copy={copy}
        waitingForManager={false}
        readback={false}
        waitingSeconds={0}
      />,
    );
    expect(screen.queryByLabelText(/Replied in/)).not.toBeInTheDocument();
  });
});
