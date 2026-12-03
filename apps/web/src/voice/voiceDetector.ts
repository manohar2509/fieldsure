// A small energy detector for barge-in on the microphone. It needs a few loud frames in a row to
// start, and a run of quiet frames to stop, so a click or a cough does not cut the reply.

export type VoiceChange = "start" | "end" | null;

export class VoiceDetector {
  private loud = 0;
  private quiet = 0;
  private active = false;

  constructor(
    private readonly threshold: number,
    private readonly startFrames: number,
    private readonly endFrames: number,
  ) {}

  push(level: number): VoiceChange {
    if (level >= this.threshold) {
      this.loud++;
      this.quiet = 0;
      if (!this.active && this.loud >= this.startFrames) {
        this.active = true;
        return "start";
      }
    } else {
      this.quiet++;
      this.loud = 0;
      if (this.active && this.quiet >= this.endFrames) {
        this.active = false;
        return "end";
      }
    }
    return null;
  }
}

export function rms(frame: Float32Array): number {
  let sum = 0;
  for (const s of frame) sum += s * s;
  return frame.length === 0 ? 0 : Math.sqrt(sum / frame.length);
}
