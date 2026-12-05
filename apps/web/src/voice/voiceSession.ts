// One voice session: the socket to /v1/voice plus the audio engine, kept in step. The rules it
// follows: microphone audio is sent only when the server should hear it (always in listening
// mode, only while the button is held in push-to-talk); and when the technician speaks over the
// reply, playback is flushed here first and the server is told after, so the reply stops at once.

import type { AudioEngine, AudioEngineEvents } from "./audioEngine";
import { micKindOf, micMessage } from "./micError";
import { frameLevel, micLevel } from "./micLevel";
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
  private requestedMode: VoiceMode = "listening";
  private modeRequest: VoiceMode | null = null;
  private helloAcknowledged = false;
  private modePending = false;
  private pttHeld = false;
  private speaking = false;
  private playbackId: string | null = null;
  private playbackFailed = false;
  private helloSent = false;
  private ready = false;
  private startupTimer: ReturnType<typeof setTimeout> | null = null;
  private cancelStart: (() => void) | null = null;

  constructor(private readonly options: VoiceSessionOptions) {}

  // The order matters. The microphone and both audio contexts are made ready first, inside the
  // tap that started the session; only then is the socket opened, so the server's 10 second wait
  // for `hello` never runs while the phone is still asking for permission. Audio is sent only
  // after `hello`, because the server closes a socket whose first message is not `hello`.
  async start(): Promise<void> {
    const { dispatch } = this.options;
    dispatch({ type: "connecting" });
    const engine = this.options.createEngine(this.engineEvents());
    this.engine = engine;
    try {
      await engine.start();
      if (this.engine !== engine) {
        // Stop or unmount came while permission was pending.
        engine.stop();
        return;
      }
      const socket = this.options.createSocket();
      socket.binaryType = "arraybuffer";
      this.socket = socket;
      this.startupTimer = setTimeout(() => {
        if (this.socket !== socket || this.ready) return;
        this.stop();
        dispatch({ type: "closed", code: "network", error: "Voice initialization timed out." });
      }, 30000);
      socket.onmessage = (event) => {
        if (this.socket === socket) this.onSocketMessage(event);
      };
      await new Promise<void>((resolve, reject) => {
        this.cancelStart = () => reject(new Error("Voice connection closed while starting."));
        socket.onopen = () => resolve();
        socket.onerror = () => reject(new Error("Could not reach the voice service."));
        socket.onclose = (event) => {
          if (this.socket !== socket) return;
          if (!this.helloSent) {
            reject(new Error("Voice connection closed while starting. Start again."));
            return;
          }
          this.stop();
          dispatch(
            event?.code === 1008
              ? {
                  type: "closed",
                  code: "server",
                  error:
                    "Voice access was refused. Start again after checking your sign-in and job assignment.",
                }
              : { type: "closed" },
          );
        };
      });
      this.cancelStart = null;
      if (this.socket !== socket || socket.readyState !== WebSocket.OPEN)
        throw new Error("Voice connection closed while starting. Start again.");
      this.send({
        type: "hello",
        token: this.options.token,
        work_order_id: this.options.workOrderId,
        mode: this.mode,
      });
      this.helloSent = true;
      dispatch({ type: "mode", mode: this.mode });
    } catch (error) {
      // Explicit Stop or replacement owns its state; this old start must stay silent.
      if (this.engine !== engine) return;
      this.stop();
      const kind = micKindOf(error);
      dispatch({
        type: "closed",
        error: kind ? micMessage(kind) : describe(error),
        code: kind ?? "network",
      });
    }
  }

  stop(): void {
    if (this.startupTimer !== null) clearTimeout(this.startupTimer);
    this.startupTimer = null;
    this.ready = false;
    this.cancelStart?.();
    this.cancelStart = null;
    this.engine?.stop();
    this.engine = null;
    if (this.socket) {
      this.socket.onclose = null;
      this.socket.onopen = null;
      this.socket.onerror = null;
      this.socket.onmessage = null;
      this.socket.close();
      this.socket = null;
    }
    this.speaking = false;
    this.pttHeld = false;
    this.playbackId = null;
    this.playbackFailed = false;
    this.helloSent = false;
    this.modeRequest = null;
    this.helloAcknowledged = false;
    this.modePending = false;
    micLevel.reset();
  }

  pttDown(): void {
    if (!this.ready || this.mode !== "ptt" || this.modePending) return;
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
    if (mode === this.requestedMode) return;
    this.requestedMode = mode;
    // Finish the held speech burst before asking the server to renew in another mode.
    if (this.pttHeld && this.helloSent) this.pttUp();
    if (this.helloSent) {
      // The server may defer renewal until speech or confirmation finishes.
      // Capture and the talk button follow its acknowledgment, not this request.
      this.modePending = true;
      this.options.dispatch({ type: "mode_pending", pending: true });
      if (this.helloAcknowledged) {
        this.modeRequest = mode;
        this.send({ type: "set_mode", mode });
      }
    } else {
      this.mode = mode;
      this.pttHeld = false;
      this.options.dispatch({ type: "mode", mode });
    }
  }

  tapConfirm(draftId: string, version: number, hash: string): void {
    this.send({ type: "tap_confirm", draft_id: draftId, version, hash });
  }

  private engineEvents(): AudioEngineEvents {
    return {
      onFrame: (samples) => {
        const sending = !this.modePending && (this.mode === "listening" || this.pttHeld);
        micLevel.push(sending ? frameLevel(samples) : 0);
        if (this.ready && sending && this.socket?.readyState === WebSocket.OPEN) {
          this.socket.send(int16ToBytes(samples));
        }
      },
      onMicLost: () => {
        this.stop();
        this.options.dispatch({
          type: "closed",
          error: micMessage("mic_lost"),
          code: "mic_lost",
        });
      },
      onVoice: (change) => {
        if (change === "start" && this.ready && !this.modePending && this.mode === "listening")
          this.send({ type: "speech_start" });
        if (change === "start" && !this.modePending && this.mode === "listening" && this.speaking) {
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
      onPlaybackDone: (id = null) => {
        if (this.playbackFailed || id !== this.playbackId) return;
        this.speaking = false;
        this.options.dispatch({ type: "playback_done" });
        this.send({ type: "playback_done", id });
      },
      onPlaybackOverflow: (id = null) => {
        if (id !== this.playbackId || this.playbackFailed) return;
        this.playbackFailed = true;
        this.speaking = false;
        this.engine?.flush();
        this.send({ type: "playback_failed", id, reason: "overflow" });
        this.options.dispatch({
          type: "server",
          message: {
            type: "error",
            code: "CONFIRMATION_REQUIRED",
            message:
              "Audio playback was interrupted. Request a fresh read-back or use the review card.",
          },
        });
      },
    };
  }

  private onSocketMessage(event: MessageEvent): void {
    if (event.data instanceof ArrayBuffer) {
      if (!this.playbackFailed) this.engine?.play(bytesToInt16(event.data));
      return;
    }
    const message = typeof event.data === "string" ? parseServerMessage(event.data) : null;
    if (!message) return;
    if (message.type === "ready") {
      if (!this.helloSent || this.ready) return;
      this.ready = true;
      if (this.startupTimer !== null) clearTimeout(this.startupTimer);
      this.startupTimer = null;
      this.options.dispatch({ type: "open" });
    } else if (message.type === "session_control") {
      this.stop();
    } else if (message.type === "flush") {
      this.engine?.flush();
      this.speaking = false;
      this.playbackId = null;
      this.playbackFailed = false;
    } else if (message.type === "playback") {
      this.playbackId = message.id;
      this.playbackFailed = false;
      this.speaking = false;
      this.engine?.beginPlayback(message.id);
    } else if (message.type === "mode") {
      this.mode = message.mode;
      if (!this.helloAcknowledged) {
        this.helloAcknowledged = true;
        if (this.requestedMode !== this.mode) {
          this.modeRequest = this.requestedMode;
          this.send({ type: "set_mode", mode: this.requestedMode });
        }
      } else if (this.modeRequest === message.mode) {
        this.modeRequest = null;
      }
      this.modePending = this.modeRequest !== null;
      this.options.dispatch({ type: "mode_pending", pending: this.modePending });
    }
    this.options.dispatch({ type: "server", message });
  }

  private send(message: ClientMessage): void {
    if (this.socket?.readyState === WebSocket.OPEN) this.socket.send(encodeMessage(message));
  }
}

function describe(error: unknown): string {
  return error instanceof Error ? error.message : "The voice session could not start.";
}
