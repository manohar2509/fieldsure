import { describe, expect, it } from "vitest";
import { encodeMessage, parseClientMessage, parseServerMessage } from "./protocol";

describe("voice protocol", () => {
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
