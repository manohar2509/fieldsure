// The playback buffer. It is bounded: when the server sends audio faster than it plays, the
// oldest audio is dropped, so the delay can never grow without limit. `flush` empties it at
// once, which is what barge-in needs. It runs inside the playback worklet, so a flush takes
// effect on the very next audio block.

export class PlaybackQueue {
  private chunks: Float32Array[] = [];
  private queued = 0;
  private offset = 0; // samples already played from chunks[0]
  private silent = 0; // samples of silence since the queue last had audio
  private playedSinceDone = false;

  constructor(
    private readonly maxSamples: number,
    private readonly doneAfterSamples: number,
  ) {}

  get length(): number {
    return this.queued;
  }

  push(samples: Float32Array): void {
    this.chunks.push(samples);
    this.queued += samples.length;
    while (this.queued > this.maxSamples && this.chunks.length > 1) {
      const dropped = this.chunks.shift() as Float32Array;
      this.queued -= dropped.length - this.offset;
      this.offset = 0;
    }
  }

  flush(): void {
    this.chunks = [];
    this.queued = 0;
    this.offset = 0;
    this.silent = 0;
    this.playedSinceDone = false;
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
