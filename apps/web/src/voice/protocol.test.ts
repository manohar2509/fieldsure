import { describe, expect, it } from "vitest";
import { encodeMessage, parseClientMessage, parseServerMessage } from "./protocol";

describe("voice protocol", () => {
  it("requires a binding for playback completion and a valid read-back marker", () => {
    expect(parseServerMessage('{"type":"playback","id":"nonce"}')).toEqual({
      type: "playback",
      id: "nonce",
    });
    expect(parseServerMessage('{"type":"playback"}')).toBeNull();
    expect(parseServerMessage('{"type":"latency","ms":1800}')).toEqual({
      type: "latency",
      ms: 1800,
    });
    expect(parseServerMessage('{"type":"latency","ms":"fast"}')).toBeNull();
    expect(parseServerMessage('{"type":"latency","ms":-1}')).toBeNull();
    expect(parseClientMessage('{"type":"playback_done"}')).toBeNull();
    expect(parseClientMessage('{"type":"playback_done","id":null}')).toEqual({
      type: "playback_done",
      id: null,
    });
    expect(
      parseClientMessage('{"type":"playback_failed","id":"nonce","reason":"overflow"}'),
    ).toEqual({ type: "playback_failed", id: "nonce", reason: "overflow" });
  });
  it("round-trips a server message", () => {
    const text = encodeMessage({ type: "show_tap", reason: "readback_failed" });
    expect(parseServerMessage(text)).toEqual({ type: "show_tap", reason: "readback_failed" });
  });

  it("round-trips a client message", () => {
    const message = { type: "tap_confirm", draft_id: "D-1", version: 2, hash: "ab" } as const;
    expect(parseClientMessage(encodeMessage(message))).toEqual(message);
  });

  it("ignores text that is not a known message", () => {
    expect(parseServerMessage("garbage")).toBeNull();
    expect(parseServerMessage('{"type":"surprise"}')).toBeNull();
    expect(parseServerMessage('{"no":"type"}')).toBeNull();
    expect(parseServerMessage('{"type":"ptt_start"}')).toBeNull();
  });
});

it("accepts only the reviewed session control actions", () => {
  expect(parseServerMessage('{"type":"session_control","action":"pause"}')).toEqual({
    type: "session_control",
    action: "pause",
  });
  expect(parseServerMessage('{"type":"session_control","action":"end"}')).toEqual({
    type: "session_control",
    action: "end",
  });
  expect(parseServerMessage('{"type":"session_control","action":"cancel"}')).toBeNull();
  expect(
    parseServerMessage('{"type":"session_control","action":"pause","reason":"waiting_timeout"}'),
  ).toEqual({ type: "session_control", action: "pause", reason: "waiting_timeout" });
  expect(
    parseServerMessage('{"type":"session_control","action":"pause","reason":"other"}'),
  ).toBeNull();
});
