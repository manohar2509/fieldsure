// The messages on WS /v1/voice. Audio travels as binary frames (PCM, signed 16 bit, little
// endian, mono): 16 kHz from the browser, 24 kHz from the server. Everything else is JSON text.
// The socket cannot carry an Authorization header from a browser, so the token goes in the first
// message (`hello`), never in the URL.

export const CAPTURE_RATE = 16000;
export const PLAYBACK_RATE = 24000;

export type VoiceMode = "listening" | "ptt";

export type ClientMessage =
  | { type: "hello"; token: string; work_order_id: string; mode: VoiceMode }
  | { type: "ptt_start" }
  | { type: "ptt_stop" }
  | { type: "interrupt" }
  | { type: "playback_done" }
  | { type: "tap_confirm"; draft_id: string; version: number; hash: string }
  | { type: "set_mode"; mode: VoiceMode };

export type ServerMessage =
  | { type: "mode"; mode: VoiceMode }
  | { type: "flush" }
  | { type: "show_tap"; reason: string }
  | { type: "transcript"; role: "user" | "model"; text: string; finished: boolean }
  | { type: "error"; code: string; message: string };

const SERVER_TYPES = ["mode", "flush", "show_tap", "transcript", "error"];
const CLIENT_TYPES = [
  "hello",
  "ptt_start",
  "ptt_stop",
  "interrupt",
  "playback_done",
  "tap_confirm",
  "set_mode",
];

function parseTyped(text: string, types: string[]): { type: string } | null {
  try {
    const value: unknown = JSON.parse(text);
    if (typeof value === "object" && value !== null && "type" in value) {
      const { type } = value as { type: unknown };
      if (typeof type === "string" && types.includes(type)) return value as { type: string };
    }
  } catch {
    // Not JSON: ignored like any unknown message.
  }
  return null;
}

export const parseServerMessage = (text: string) =>
  parseTyped(text, SERVER_TYPES) as ServerMessage | null;
export const parseClientMessage = (text: string) =>
  parseTyped(text, CLIENT_TYPES) as ClientMessage | null;
export const encodeMessage = (message: ClientMessage | ServerMessage) => JSON.stringify(message);
