// The browser side of the audio path: microphone capture and speaker playback, each in an
// AudioWorklet. The microphone is asked for echo cancellation, noise suppression and automatic
// gain, because a technician speaks near a compressor.

import type { CaptureMessage } from "./capture.worklet";
import captureUrl from "./capture.worklet.ts?worker&url";
import { micError, micKindOf } from "./micError";
import { int16ToFloat } from "./pcm";
import type { PlaybackEvent } from "./playback.worklet";
import playbackUrl from "./playback.worklet.ts?worker&url";
import { CAPTURE_RATE, PLAYBACK_RATE } from "./protocol";

export interface AudioEngineEvents {
  onFrame(samples: Int16Array): void;
  onVoice(change: "start" | "end"): void;
  // The microphone track ended while the session was running (unplugged, taken by a call).
  onMicLost(): void;
  onPlaybackStart(): void;
  onPlaybackDone(id?: string | null): void;
  onPlaybackOverflow(id?: string | null): void;
}

export interface AudioEngine {
  start(): Promise<void>;
  stop(): void;
  play(samples: Int16Array): void;
  flush(): void;
  beginPlayback(id: string | null): void;
}

export const MIC_CONSTRAINTS: MediaTrackConstraints = {
  channelCount: 1,
  noiseSuppression: true,
  echoCancellation: true,
  autoGainControl: true,
};

export function createAudioEngine(events: AudioEngineEvents): AudioEngine {
  let stream: MediaStream | null = null;
  let captureContext: AudioContext | null = null;
  let playbackContext: AudioContext | null = null;
  let playbackNode: AudioWorkletNode | null = null;
  let micNode: MediaStreamAudioSourceNode | null = null;
  let playbackId: string | null = null;
  let stopped = false;

  // A phone call or a locked screen can suspend a context. Try to resume it whenever the
  // context changes state or the page comes back to the front.
  const wake = () => {
    if (document.visibilityState === "hidden") return;
    for (const context of [captureContext, playbackContext]) {
      if (context && !stopped && context.state !== "running" && context.state !== "closed")
        void context.resume().catch(() => undefined);
    }
  };
  const keepRunning = (context: AudioContext) =>
    context.addEventListener("statechange", () => {
      if (document.visibilityState !== "hidden") wake();
    });
  return {
    async start() {
      if (!navigator.mediaDevices?.getUserMedia) {
        throw micError(window.isSecureContext === false ? "insecure" : "no_mic");
      }
      // Both contexts are created and resumed before the first await, so the tap that started
      // the session still counts as a user gesture (Safari keeps a late context silent).
      document.addEventListener("visibilitychange", wake);
      captureContext = new AudioContext({ sampleRate: CAPTURE_RATE });
      playbackContext = new AudioContext({ sampleRate: PLAYBACK_RATE });
      const contexts = [captureContext, playbackContext];
      contexts.forEach(keepRunning);
      await Promise.all(contexts.map((context) => context.resume()));

      try {
        stream = await navigator.mediaDevices.getUserMedia({ audio: MIC_CONSTRAINTS });
      } catch (error) {
        const kind = micKindOf(error);
        throw kind ? micError(kind) : error;
      }
      stream.getAudioTracks()[0]?.addEventListener("ended", () => events.onMicLost());

      await captureContext.audioWorklet.addModule(captureUrl);
      const capture = new AudioWorkletNode(captureContext, "capture");
      capture.port.onmessage = (event: MessageEvent<CaptureMessage>) => {
        if (event.data.type === "frame") events.onFrame(event.data.samples);
        else events.onVoice(event.data.change);
      };
      micNode = captureContext.createMediaStreamSource(stream);
      micNode.connect(capture);

      await playbackContext.audioWorklet.addModule(playbackUrl);
      playbackNode = new AudioWorkletNode(playbackContext, "playback");
      playbackNode.port.postMessage({ type: "begin", id: playbackId });
      playbackNode.port.onmessage = (event: MessageEvent<PlaybackEvent>) => {
        if (event.data.type === "playing") events.onPlaybackStart();
        else if (event.data.type === "overflow") events.onPlaybackOverflow(event.data.id);
        else events.onPlaybackDone(event.data.id);
      };
      playbackNode.connect(playbackContext.destination);
    },

    stop() {
      stopped = true;
      document.removeEventListener("visibilitychange", wake);
      stream?.getTracks().forEach((track) => track.stop());
      void captureContext?.close();
      void playbackContext?.close();
      stream = captureContext = playbackContext = playbackNode = micNode = null;
    },

    play(samples) {
      const floats = int16ToFloat(samples);
      playbackNode?.port.postMessage({ type: "push", samples: floats }, [floats.buffer]);
    },

    flush() {
      playbackNode?.port.postMessage({ type: "flush" });
    },
    beginPlayback(id) {
      playbackId = id;
      playbackNode?.port.postMessage({ type: "begin", id });
    },
  };
}
