import { describe, expect, it } from "vitest";
import {
  initialVoiceState,
  micLabel,
  voiceReducer,
  type VoiceAction,
  type VoiceState,
} from "./voiceState";

const run = (actions: VoiceAction[], from: VoiceState = initialVoiceState) =>
  actions.reduce(voiceReducer, from);
const open = run([{ type: "connecting" }, { type: "open" }]);

describe("voiceReducer", () => {
  it("is off until the socket opens", () => {
    expect(micLabel(initialVoiceState)).toBe("Microphone off");
    expect(micLabel(run([{ type: "connecting" }]))).toBe("Microphone off");
    expect(micLabel(open)).toBe("Listening");
  });

  it("shows Speaking while the reply plays and Interrupted after a flush", () => {
    const speaking = run([{ type: "playback_started" }], open);
    expect(micLabel(speaking)).toBe("Speaking");
    const flushed = run([{ type: "server", message: { type: "flush" } }], speaking);
    expect(micLabel(flushed)).toBe("Interrupted");
    expect(micLabel(run([{ type: "playback_started" }], flushed))).toBe("Speaking");
  });

  it("marks a local barge-in as interrupted", () => {
    const state = run([{ type: "playback_started" }, { type: "barge_in" }], open);
    expect(state).toMatchObject({ modelSpeaking: false, interrupted: true });
  });

  it("shows push to talk and whether the button is held", () => {
    const ptt = run([{ type: "server", message: { type: "mode", mode: "ptt" } }], open);
    expect(micLabel(ptt)).toBe("Push to talk");
    expect(micLabel(run([{ type: "ptt", held: true }], ptt))).toBe("Push to talk: talking");
  });

  it("keeps the unfinished transcript line current and then closes it", () => {
    const say = (text: string, finished: boolean): VoiceAction => ({
      type: "server",
      message: { type: "transcript", role: "user", text, finished },
    });
    const state = run(
      [say("do", false), say("do sensor", false), say("do sensor badla", true)],
      open,
    );
    expect(state.transcript).toEqual([{ role: "user", text: "do sensor badla", finished: true }]);
    expect(run([say("haan", false)], state).transcript).toHaveLength(2);
  });

  it("asks for the tap button when the server says so", () => {
    const state = run(
      [{ type: "server", message: { type: "show_tap", reason: "readback_failed" } }],
      open,
    );
    expect(state.tapReason).toBe("readback_failed");
  });

  it("keeps the error when the connection closes", () => {
    const state = run([{ type: "closed", error: "Could not reach the voice service" }], open);
    expect(state).toMatchObject({
      connection: "closed",
      error: "Could not reach the voice service",
    });
  });

  it("starts clean on a new connection", () => {
    const dirty = run([{ type: "server", message: { type: "show_tap", reason: "x" } }], open);
    expect(run([{ type: "connecting" }], dirty).tapReason).toBeNull();
  });
});
