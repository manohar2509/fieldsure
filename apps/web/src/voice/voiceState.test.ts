import { describe, expect, it } from "vitest";
import {
  initialVoiceState,
  micKey,
  voiceReducer,
  type VoiceAction,
  type VoiceState,
} from "./voiceState";

const run = (actions: VoiceAction[], from: VoiceState = initialVoiceState) =>
  actions.reduce(voiceReducer, from);
const open = run([{ type: "connecting" }, { type: "open" }]);

describe("voiceReducer", () => {
  it("is off until the socket opens", () => {
    expect(micKey(initialVoiceState)).toBe("off");
    expect(micKey(run([{ type: "connecting" }]))).toBe("connecting");
    expect(micKey(open)).toBe("listening");
  });

  it("calls a closed session blocked only when the microphone is the problem", () => {
    for (const code of ["permission", "insecure", "no_mic", "mic_lost"] as const) {
      expect(micKey(run([{ type: "closed", error: "x", code }], open))).toBe("blocked");
    }
    expect(micKey(run([{ type: "closed", error: "x", code: "network" }], open))).toBe("off");
  });

  it("shows Speaking while the reply plays and Interrupted after a flush", () => {
    const speaking = run([{ type: "playback_started" }], open);
    expect(micKey(speaking)).toBe("speaking");
    const flushed = run([{ type: "server", message: { type: "flush" } }], speaking);
    expect(micKey(flushed)).toBe("interrupted");
    expect(micKey(run([{ type: "playback_started" }], flushed))).toBe("speaking");
  });

  it("marks a local barge-in as interrupted", () => {
    const state = run([{ type: "playback_started" }, { type: "barge_in" }], open);
    expect(state).toMatchObject({ modelSpeaking: false, interrupted: true });
  });

  it("shows push to talk and whether the button is held", () => {
    const ptt = run([{ type: "server", message: { type: "mode", mode: "ptt" } }], open);
    expect(micKey(ptt)).toBe("ptt");
    expect(micKey(run([{ type: "ptt", held: true }], ptt))).toBe("pttHeld");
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

  it("drops a finished empty transcript, which the server sends for a marker", () => {
    const say = (text: string, finished: boolean): VoiceAction => ({
      type: "server",
      message: { type: "transcript", role: "model", text, finished },
    });
    const state = run([say("<!-- Sil", false), say("", true)], open);
    expect(state.transcript).toEqual([]);
  });

  it("keeps the last reply time", () => {
    expect(open.latencyMs).toBeNull();
    const state = run(
      [
        { type: "server", message: { type: "latency", ms: 2100 } },
        { type: "server", message: { type: "latency", ms: 1500 } },
      ],
      open,
    );
    expect(state.latencyMs).toBe(1500);
  });

  it("asks for the tap button when the server says so", () => {
    const state = run(
      [{ type: "server", message: { type: "show_tap", reason: "readback_failed" } }],
      open,
    );
    expect(state.tapReason).toBe("readback_failed");
  });

  it("preserves the manager timeout reason for the stopped card", () => {
    expect(
      run([
        {
          type: "server",
          message: { type: "session_control", action: "pause", reason: "waiting_timeout" },
        },
      ]),
    ).toMatchObject({ sessionControl: "pause", sessionReason: "waiting_timeout" });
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

  it("keeps a reconnect flag through a new attempt and clears it when the session opens", () => {
    const trying = run([{ type: "reconnecting" }], open);
    expect(trying).toMatchObject({ connection: "closed", reconnecting: true, gaveUp: false });
    const again = run([{ type: "connecting" }], trying);
    expect(again).toMatchObject({ connection: "connecting", reconnecting: true });
    expect(run([{ type: "open" }], again)).toMatchObject({ reconnecting: false, gaveUp: false });
  });

  it("marks the end of the tries", () => {
    const gone = run([{ type: "reconnecting" }, { type: "gave_up" }], open);
    expect(gone).toMatchObject({ connection: "closed", reconnecting: false, gaveUp: true });
  });

  it("keeps why a session failed, so the screen can say it in the user's language", () => {
    expect(run([{ type: "closed", error: "x", code: "permission" }], open).errorCode).toBe(
      "permission",
    );
    const server = run(
      [{ type: "server", message: { type: "error", code: "X", message: "m" } }],
      open,
    );
    expect(server.errorCode).toBe("server");
    expect(
      run([{ type: "server", message: { type: "playback", id: "p" } }], server).errorCode,
    ).toBeNull();
  });
});
