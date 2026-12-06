import { VoiceSession } from "../src/voice/voiceSession";
import type { AudioEngineEvents } from "../src/voice/audioEngine";

const start = document.querySelector<HTMLButtonElement>("#start")!;
const speech = document.querySelector<HTMLButtonElement>("#speech")!;
const status = document.querySelector<HTMLParagraphElement>("#status")!;
const evidence = document.querySelector<HTMLPreElement>("#evidence")!;
const record = { connections: 0, ready: 0, binary: 0, binaryBeforeReady: 0, captureStops: 0 };
let session: VoiceSession | null = null;
let socket: WebSocket | null = null;
let events: AudioEngineEvents | null = null;
let ready = false;
let token = "";
const show = () => {
  evidence.textContent = JSON.stringify(record, null, 2);
};

start.onclick = async () => {
  session?.stop();
  ready = false;
  session = new VoiceSession({
    token,
    workOrderId: "WO-4412",
    createSocket: () => {
      record.connections++;
      socket = new WebSocket(`ws://${location.host}/v1/voice`);
      const send = socket.send.bind(socket);
      socket.send = (data) => {
        if (typeof data !== "string") {
          record.binary++;
          if (!ready) record.binaryBeforeReady++;
        }
        send(data);
        show();
      };
      return socket;
    },
    createEngine: (callbacks) => {
      events = callbacks;
      return {
        start: async () => {},
        stop: () => {
          record.captureStops++;
          show();
        },
        play: () => {},
        flush: () => {},
        beginPlayback: () => {},
      };
    },
    dispatch: (action) => {
      if (action.type === "open") {
        ready = true;
        record.ready++;
      }
      if (action.type === "closed") ready = false;
      speech.disabled = !ready;
      status.textContent = `${action.type}; connection ${record.connections}`;
      show();
    },
  });
  await session.start();
  // hello alone must not allow queued startup audio to leave this browser.
  events?.onFrame(new Int16Array(320));
};
speech.onclick = () => {
  events?.onVoice("start");
  events?.onFrame(new Int16Array(320));
};
document.querySelector<HTMLButtonElement>("#stop")!.onclick = () => {
  session?.stop();
  ready = false;
  speech.disabled = true;
  status.textContent = "Stopped";
  show();
};
document.querySelector<HTMLButtonElement>("#drop")!.onclick = () => socket?.close();

const response = await fetch("/v1/auth/demo", {
  method: "POST",
  headers: { "Content-Type": "application/json" },
  body: JSON.stringify({ user_id: "T-17" }),
});
if (response.ok) {
  token = (await response.json()).access_token;
  start.disabled = false;
  status.textContent = "Ready to test the isolated fixture";
} else status.textContent = "Local fixture sign-in failed";
show();
