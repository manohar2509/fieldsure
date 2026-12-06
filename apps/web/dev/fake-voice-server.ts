// An explicit stand-in for WS /v1/voice. It speaks the typed protocol in
// src/voice/protocol.ts so /tech can be built and checked without Gemini:
//   - it answers `hello` with the mode,
//   - after about a second of microphone audio (or a push-to-talk release) it "hears" a phrase
//     and replies with a tone, sent in real time as 24 kHz PCM,
//   - `interrupt` or `ptt_start` while it is talking stops the tone and sends `flush`,
//   - `tap_confirm` is answered with a transcript line,
//   - each reply is followed by a `latency` message (a fixed sample, not a measurement).
// It checks that `hello` carries a token but never prints it. Run: npm run dev:voice

import { WebSocketServer, type WebSocket } from "ws";
import { int16ToBytes } from "../src/voice/pcm";
import {
  encodeMessage,
  parseClientMessage,
  PLAYBACK_RATE,
  type ServerMessage,
  type VoiceMode,
} from "../src/voice/protocol";

const PORT = Number(process.env.VOICE_PORT ?? 8788);
const HEARD_AFTER_BYTES = 16000 * 2; // one second of 16 kHz audio
const FRAME_MS = 20;
const REPLY_SECONDS = 2;

function tone(): Int16Array[] {
  const perFrame = (PLAYBACK_RATE * FRAME_MS) / 1000;
  const frames: Int16Array[] = [];
  for (let f = 0; f < (REPLY_SECONDS * 1000) / FRAME_MS; f++) {
    frames.push(
      Int16Array.from({ length: perFrame }, (_, i) =>
        Math.round(Math.sin((2 * Math.PI * 440 * (f * perFrame + i)) / PLAYBACK_RATE) * 6000),
      ),
    );
  }
  return frames;
}

const server = new WebSocketServer({ port: PORT, path: "/v1/voice" });

server.on("connection", (socket: WebSocket) => {
  let mode: VoiceMode = "listening";
  let heard = 0;
  let speaking: NodeJS.Timeout | null = null;
  let greeted = false;

  const say = (message: ServerMessage) => socket.send(encodeMessage(message));

  function stopSpeaking(): boolean {
    if (!speaking) return false;
    clearInterval(speaking);
    speaking = null;
    return true;
  }

  function reply() {
    heard = 0;
    // Explicit development scenario; no speech recognition is claimed by this fake.
    const control = process.env.VOICE_SESSION_CONTROL;
    if (control === "pause" || control === "end") {
      stopSpeaking();
      say({ type: "session_control", action: control });
      return;
    }
    say({ type: "transcript", role: "user", text: "do pressure sensor badlo", finished: true });
    say({
      type: "transcript",
      role: "model",
      text: "Theek hai. This is a test reply.",
      finished: true,
    });
    say({ type: "latency", ms: 1800 });
    const frames = tone();
    let next = 0;
    speaking = setInterval(() => {
      const frame = frames[next++];
      if (frame) socket.send(int16ToBytes(frame));
      else stopSpeaking();
    }, FRAME_MS);
  }

  socket.on("message", (data, isBinary) => {
    if (isBinary) {
      if (!greeted) return;
      heard += (data as Buffer).length;
      if (mode === "listening" && heard >= HEARD_AFTER_BYTES && !speaking) reply();
      return;
    }
    const message = parseClientMessage(data.toString());
    if (!message) return;
    switch (message.type) {
      case "hello":
        if (!message.token) return socket.close(4401, "token missing");
        greeted = true;
        mode = message.mode;
        say({ type: "mode", mode });
        say({ type: "ready" });
        break;
      case "set_mode":
        mode = message.mode;
        say({ type: "mode", mode });
        break;
      case "interrupt":
      case "playback_failed":
      case "ptt_start":
        heard = 0;
        if (stopSpeaking()) say({ type: "flush" });
        break;
      case "ptt_stop":
        if (heard > 0) reply();
        break;
      case "tap_confirm":
        say({
          type: "transcript",
          role: "model",
          text: `Tap received for version ${message.version}. This server confirms nothing.`,
          finished: true,
        });
        break;
      default:
        break;
    }
  });

  socket.on("close", stopSpeaking);
});

console.log(`fake voice server on ws://localhost:${PORT}/v1/voice`);
