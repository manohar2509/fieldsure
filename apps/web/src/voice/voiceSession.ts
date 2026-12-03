// One voice session: the socket to /v1/voice plus the audio engine, kept in step. The rules it
// follows: microphone audio is sent only when the server should hear it (always in listening
// mode, only while the button is held in push-to-talk); and when the technician speaks over the
// reply, playback is flushed here first and the server is told after, so the reply stops at once.

import type { AudioEngine, AudioEngineEvents } from "./audioEngine";
import { bytesToInt16, int16ToBytes } from "./pcm";
import { encodeMessage, parseServerMessage, type ClientMessage, type VoiceMode } from "./protocol";
import type { VoiceAction } from "./voiceState";

export interface VoiceSessionOptions {
  token: string;
  workOrderId: string;
  createSocket: () => WebSocket;
  createEngine: (events: AudioEngineEvents) => AudioEngine;
  dispatch: (action: VoiceAction) => void;
}

export class VoiceSession {
  private socket: WebSocket | null = null;
  private engine: AudioEngine | null = null;
  private mode: VoiceMode = "listening";
  private pttHeld = false;
  private speaking = false;

  constructor(private readonly options: VoiceSessionOptions) {}

  async start(): Promise<void> {
    const { dispatch } = this.options;
    dispatch({ type: "connecting" });
    const socket = this.options.createSocket();
    socket.binaryType = "arraybuffer";
    this.socket = socket;
    socket.onmessage = (event) => this.onSocketMessage(event);
    socket.onclose = () => dispatch({ type: "closed" });
    this.engine = this.options.createEngine(this.engineEvents());
    try {
      await new Promise<void>((resolve, reject) => {
        socket.onopen = () => resolve();
        socket.onerror = () => reject(new Error("Could not reach the voice service."));
      });
      this.send({
        type: "hello",
        token: this.options.token,
        work_order_id: this.options.workOrderId,
        mode: this.mode,
      });
      await this.engine.start();
      dispatch({ type: "open" });
    } catch (error) {
      this.stop();
      dispatch({ type: "closed", error: describe(error) });
    }
  }

  stop(): void {
    this.engine?.stop();
    this.engine = null;
    if (this.socket) {
      this.socket.onclose = null;
      this.socket.close();
      this.socket = null;
    }
    this.speaking = false;
    this.pttHeld = false;
  }

  pttDown(): void {
    if (this.mode !== "ptt") return;
    this.pttHeld = true;
    this.engine?.flush();
    this.speaking = false;
    this.options.dispatch({ type: "barge_in" });
    this.options.dispatch({ type: "ptt", held: true });
    this.send({ type: "ptt_start" });
  }

  pttUp(): void {
    if (!this.pttHeld) return;
    this.pttHeld = false;
    this.options.dispatch({ type: "ptt", held: false });
    this.send({ type: "ptt_stop" });
  }

  setMode(mode: VoiceMode): void {
    this.mode = mode;
    this.pttHeld = false;
    this.options.dispatch({ type: "mode", mode });
    this.send({ type: "set_mode", mode });
  }

  tapConfirm(draftId: string, version: number, hash: string): void {
    this.send({ type: "tap_confirm", draft_id: draftId, version, hash });
  }

  private engineEvents(): AudioEngineEvents {
    return {
      onFrame: (samples) => {
        const open = this.socket?.readyState === WebSocket.OPEN;
        if (open && (this.mode === "listening" || this.pttHeld)) {
          this.socket?.send(int16ToBytes(samples));
        }
      },
      onVoice: (change) => {
        if (change === "start" && this.mode === "listening" && this.speaking) {
          this.engine?.flush();
          this.speaking = false;
          this.options.dispatch({ type: "barge_in" });
          this.send({ type: "interrupt" });
        }
      },
      onPlaybackStart: () => {
        this.speaking = true;
        this.options.dispatch({ type: "playback_started" });
      },
      onPlaybackDone: () => {
        this.speaking = false;
        this.options.dispatch({ type: "playback_done" });
        this.send({ type: "playback_done" });
      },
    };
  }

  private onSocketMessage(event: MessageEvent): void {
    if (event.data instanceof ArrayBuffer) {
      this.engine?.play(bytesToInt16(event.data));
      return;
    }
    const message = typeof event.data === "string" ? parseServerMessage(event.data) : null;
    if (!message) return;
    if (message.type === "flush") {
      this.engine?.flush();
      this.speaking = false;
    } else if (message.type === "mode") {
      this.mode = message.mode;
    }
    this.options.dispatch({ type: "server", message });
  }

  private send(message: ClientMessage): void {
    if (this.socket?.readyState === WebSocket.OPEN) this.socket.send(encodeMessage(message));
  }
}

function describe(error: unknown): string {
  if (error instanceof DOMException && error.name === "NotAllowedError") {
    return "Microphone permission was refused. Allow it in the browser and try again.";
  }
  return error instanceof Error ? error.message : "The voice session could not start.";
}
