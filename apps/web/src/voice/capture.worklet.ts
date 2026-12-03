// Runs on the audio thread. Turns microphone audio into 20 ms frames of 16 kHz mono PCM and
// reports when the technician starts or stops speaking.

import { floatToInt16, FrameChunker, StreamResampler } from "./pcm";
import { CAPTURE_RATE } from "./protocol";
import { rms, VoiceDetector } from "./voiceDetector";

export type CaptureMessage =
  { type: "frame"; samples: Int16Array } | { type: "voice"; change: "start" | "end" };

const FRAME_SAMPLES = CAPTURE_RATE / 50; // 20 ms
const VOICE_THRESHOLD = 0.04;
const VOICE_START_FRAMES = 3; // 60 ms of speech before barge-in
const VOICE_END_FRAMES = 25; // 500 ms of quiet

class CaptureProcessor extends AudioWorkletProcessor {
  private readonly resampler = new StreamResampler(sampleRate, CAPTURE_RATE);
  private readonly chunker = new FrameChunker(FRAME_SAMPLES);
  private readonly detector = new VoiceDetector(
    VOICE_THRESHOLD,
    VOICE_START_FRAMES,
    VOICE_END_FRAMES,
  );

  process(inputs: Float32Array[][]): boolean {
    const input = inputs[0]?.[0];
    if (!input) return true;
    const samples = floatToInt16(this.resampler.process(input));
    for (const frame of this.chunker.push(samples)) {
      const level = rms(Float32Array.from(frame, (s) => s / 0x8000));
      const change = this.detector.push(level);
      if (change) this.port.postMessage({ type: "voice", change } satisfies CaptureMessage);
      this.port.postMessage({ type: "frame", samples: frame } satisfies CaptureMessage, [
        frame.buffer,
      ]);
    }
    return true;
  }
}

registerProcessor("capture", CaptureProcessor);
