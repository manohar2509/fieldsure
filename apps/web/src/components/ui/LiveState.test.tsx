import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { copyFor } from "../../core/copy";
import { initialVoiceState, type VoiceState } from "../../voice/voiceState";
import { LiveState, liveStateFlags, liveStateOf, type LiveStateName } from "./LiveState";

const open: VoiceState = { ...initialVoiceState, connection: "open" };

describe("liveStateOf follows the real voice state", () => {
  const cases: [string, Parameters<typeof liveStateOf>[0], LiveStateName][] = [
    ["not started", { voice: initialVoiceState }, "micOff"],
    ["connecting", { voice: { ...initialVoiceState, connection: "connecting" } }, "connecting"],
    ["open and quiet", { voice: open }, "listening"],
    ["technician talking", { voice: open, userSpeaking: true }, "hearing"],
    ["push to talk held", { voice: { ...open, pttHeld: true } }, "hearing"],
    ["a tool is running", { voice: open, checking: true }, "checking"],
    ["agent talking", { voice: { ...open, modelSpeaking: true } }, "speaking"],
    ["waiting for the manager", { voice: open, waitingForManager: true }, "waiting"],
    ["read-back open", { voice: open, readback: true, waitingForManager: true }, "readback"],
    [
      "reconnecting",
      { voice: { ...open, connection: "closed", reconnecting: true } },
      "reconnecting",
    ],
    ["gave up", { voice: { ...initialVoiceState, connection: "closed", gaveUp: true } }, "failed"],
    [
      "mic blocked",
      { voice: { ...initialVoiceState, connection: "closed", errorCode: "permission" } },
      "failed",
    ],
  ];
  it.each(cases)("%s", (_name, input, expected) => {
    expect(liveStateOf(input)).toBe(expected);
  });

  it("gives boolean helpers so screens do not compare strings", () => {
    expect(liveStateFlags("hearing").isListening).toBe(true);
    expect(liveStateFlags("checking").isBusy).toBe(true);
    expect(liveStateFlags("failed").isBlocked).toBe(true);
    expect(
      liveStateFlags("micOff", { ...initialVoiceState, sessionControl: "end" }).isFinished,
    ).toBe(true);
    expect(liveStateFlags("listening").isBusy).toBe(false);
  });
});

describe("LiveState", () => {
  const names: LiveStateName[] = [
    "connecting",
    "micOff",
    "listening",
    "hearing",
    "checking",
    "speaking",
    "waiting",
    "readback",
    "reconnecting",
    "failed",
  ];

  it("has a different word and icon for each of the ten states, in every language", () => {
    for (const lang of ["en", "hi-en", "te-en"] as const) {
      const words = new Set<string>();
      for (const name of names) {
        const { container, unmount } = render(<LiveState state={name} copy={copyFor(lang)} />);
        words.add(screen.getByRole("status").textContent ?? "");
        expect(container.querySelector("svg")).not.toBeNull();
        unmount();
      }
      expect(words.size).toBe(10);
    }
  });

  it("tells listening and speaking apart without colour", () => {
    const a = render(<LiveState state="listening" />);
    const listening = a.container.innerHTML;
    a.unmount();
    const b = render(<LiveState state="speaking" />);
    const stripped = (html: string) => html.replace(/live-\w+/g, "");
    expect(stripped(b.container.innerHTML)).not.toBe(stripped(listening));
  });

  it("shows the waiting seconds and the real level steps", () => {
    const { rerender } = render(<LiveState state="waiting" waitingSeconds={72} />);
    expect(screen.getByText("1:12")).toBeInTheDocument();
    rerender(<LiveState state="listening" level={0.9} />);
    expect(screen.getByRole("status")).toHaveAttribute("data-level", "3");
  });
});
