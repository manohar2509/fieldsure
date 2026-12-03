// A bounded playback buffer. Overflow aborts playback: discarded read-back audio must never
// be reported as successfully played. Only an explicit flush starts another attempt.

export class PlaybackQueue {
  private chunks: Float32Array[] = [];
  private queued = 0;
  private offset = 0; // samples already played from chunks[0]
  private silent = 0; // samples of silence since the queue last had audio
  private playedSinceDone = false;
  private failed = false;

  constructor(
    private readonly maxSamples: number,
    private readonly doneAfterSamples: number,
  ) {}

  get length(): number {
    return this.queued;
  }

  push(samples: Float32Array): boolean {
    if (this.failed) return false;
    if (this.queued + samples.length > this.maxSamples) {
      this.flush();
      this.failed = true;
      return false;
    }
    this.chunks.push(samples);
    this.queued += samples.length;
    return true;
  }

  flush(): void {
    this.chunks = [];
    this.queued = 0;
    this.offset = 0;
    this.silent = 0;
    this.playedSinceDone = false;
    this.failed = false;
  }

  // Fills `out` with queued audio and pads the rest with silence.
  pull(out: Float32Array): void {
    let written = 0;
    while (written < out.length && this.chunks.length > 0) {
      const chunk = this.chunks[0] as Float32Array;
      const take = Math.min(out.length - written, chunk.length - this.offset);
      out.set(chunk.subarray(this.offset, this.offset + take), written);
      written += take;
      this.offset += take;
      this.queued -= take;
      if (this.offset >= chunk.length) {
        this.chunks.shift();
        this.offset = 0;
      }
    }
    out.fill(0, written);
    if (written > 0) {
      this.playedSinceDone = true;
      this.silent = 0;
    } else {
      this.silent += out.length;
    }
  }

  // True once, when audio that was playing has been silent for the grace period: playback has
  // ended, not just paused between two chunks.
  takeDone(): boolean {
    if (this.playedSinceDone && this.silent >= this.doneAfterSamples) {
      this.playedSinceDone = false;
      return true;
    }
    return false;
  }
}
