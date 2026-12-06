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
  | { type: "speech_start" }
  | { type: "ptt_stop" }
  | { type: "interrupt" }
  | { type: "playback_done"; id: string | null }
  | { type: "playback_failed"; id: string | null; reason: "overflow" }
  | { type: "tap_confirm"; draft_id: string; version: number; hash: string }
  | { type: "set_mode"; mode: VoiceMode };

export type ServerMessage =
  | { type: "ready" }
  | { type: "session_control"; action: "pause" | "end"; reason?: "waiting_timeout" }
  | { type: "playback"; id: string }
  | { type: "mode"; mode: VoiceMode }
  | { type: "flush" }
  | { type: "show_tap"; reason: string }
  | { type: "transcript"; role: "user" | "model"; text: string; finished: boolean }
  | { type: "latency"; ms: number }
  | { type: "refusal"; code: string; tool: string; heard: string }
  | { type: "error"; code: string; message: string };

const SERVER_TYPES = [
  "ready",
  "session_control",
  "mode",
  "flush",
  "playback",
  "show_tap",
  "transcript",
  "latency",
  "refusal",
  "error",
];
const CLIENT_TYPES = [
  "hello",
  "ptt_start",
  "speech_start",
  "ptt_stop",
  "interrupt",
  "playback_done",
  "playback_failed",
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

export function parseServerMessage(text: string): ServerMessage | null {
  const parsed = parseTyped(text, SERVER_TYPES) as ServerMessage | null;
  if (
    parsed?.type === "playback" &&
    (typeof parsed.id !== "string" || !parsed.id || parsed.id.length > 128)
  )
    return null;
  if (parsed?.type === "session_control" && parsed.action !== "pause" && parsed.action !== "end")
    return null;
  if (
    parsed?.type === "session_control" &&
    parsed.reason !== undefined &&
    parsed.reason !== "waiting_timeout"
  )
    return null;
  if (
    parsed?.type === "latency" &&
    (typeof parsed.ms !== "number" || !Number.isFinite(parsed.ms) || parsed.ms < 0)
  )
    return null;
  if (
    parsed?.type === "refusal" &&
    (typeof parsed.code !== "string" ||
      !parsed.code ||
      typeof parsed.tool !== "string" ||
      typeof parsed.heard !== "string")
  )
    return null;
  return parsed;
}
export function parseClientMessage(text: string): ClientMessage | null {
  const parsed = parseTyped(text, CLIENT_TYPES) as ClientMessage | null;
  if (parsed?.type === "playback_done" || parsed?.type === "playback_failed") {
    if (
      parsed.id !== null &&
      (typeof parsed.id !== "string" || !parsed.id || parsed.id.length > 128)
    )
      return null;
    if (parsed.type === "playback_failed" && parsed.reason !== "overflow") return null;
  }
  return parsed;
}
export const encodeMessage = (message: ClientMessage | ServerMessage) => JSON.stringify(message);
