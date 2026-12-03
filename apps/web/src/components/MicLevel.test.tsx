import { render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import { copyFor } from "../core/copy";
import { micLevel } from "../voice/micLevel";
import { initialVoiceState, type VoiceState } from "../voice/voiceState";
import { MicLevel, micStatusKey } from "./MicLevel";

const copy = copyFor("en");
const open: VoiceState = { ...initialVoiceState, connection: "open" };

afterEach(() => micLevel.reset());

describe("MicLevel", () => {
  it("shows the level with an accessible label and value", () => {
    micLevel.push(1);
    render(<MicLevel state={open} copy={copy} />);
    const meter = screen.getByRole("meter", { name: "Microphone level" });
    expect(meter).toHaveAttribute("aria-valuenow", "8");
    expect(meter).toHaveAttribute("aria-valuetext", "Hearing you");
    expect(screen.getByRole("status")).toHaveTextContent("Hearing you");
  });

  it("reads zero when the microphone is not capturing, whatever the last level was", () => {
    micLevel.push(1);
    render(<MicLevel state={initialVoiceState} copy={copy} />);
    expect(screen.getByRole("meter")).toHaveAttribute("aria-valuenow", "0");
  });

  it("says waiting for the manager while listening for nothing else", () => {
    render(<MicLevel state={open} copy={copy} waitingForManager />);
    expect(screen.getByRole("status")).toHaveTextContent("Waiting for the manager");
  });

  it("picks the state line", () => {
    expect(micStatusKey(open, 0, false)).toBe("listening");
    expect(micStatusKey(open, 5, false)).toBe("hearing");
    expect(micStatusKey({ ...open, modelSpeaking: true }, 5, true)).toBe("speaking");
    expect(micStatusKey({ ...open, mode: "ptt" }, 5, false)).toBe("ptt");
    expect(
      micStatusKey({ ...initialVoiceState, connection: "closed", errorCode: "insecure" }, 0, false),
    ).toBe("blocked");
    expect(micStatusKey({ ...initialVoiceState, connection: "closed" }, 0, false)).toBe("off");
  });
});
