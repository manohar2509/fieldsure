// Runs on the audio thread. Plays queued PCM and empties the queue the moment it is told to.

import { PlaybackQueue } from "./playbackQueue";

export type PlaybackCommand =
  | { type: "push"; samples: Float32Array }
  | { type: "flush" }
  | { type: "begin"; id: string | null };
export type PlaybackEvent =
  | { type: "playing" }
  | { type: "done"; id: string | null }
  | { type: "overflow"; id: string | null };

const MAX_BUFFER_SECONDS = 1.5;
const DONE_AFTER_SECONDS = 0.25;

class PlaybackProcessor extends AudioWorkletProcessor {
  private readonly queue = new PlaybackQueue(
    sampleRate * MAX_BUFFER_SECONDS,
    sampleRate * DONE_AFTER_SECONDS,
  );
  private playing = false;
  private id: string | null = null;
  private failed = false;

  constructor() {
    super();
    this.port.onmessage = (event: MessageEvent<PlaybackCommand>) => {
      if (event.data.type === "push") {
        if (!this.queue.push(event.data.samples) && !this.failed) {
          this.failed = true;
          this.playing = false;
          this.port.postMessage({ type: "overflow", id: this.id } satisfies PlaybackEvent);
        }
      } else {
        this.queue.flush();
        this.playing = false;
        this.failed = false;
        this.id = event.data.type === "begin" ? event.data.id : null;
      }
    };
  }

  process(_inputs: Float32Array[][], outputs: Float32Array[][]): boolean {
    const out = outputs[0]?.[0];
    if (!out) return true;
    const hadAudio = this.queue.length > 0;
    this.queue.pull(out);
    if (hadAudio && !this.playing) {
      this.playing = true;
      this.port.postMessage({ type: "playing" } satisfies PlaybackEvent);
    }
    if (this.queue.takeDone()) {
      this.playing = false;
      this.port.postMessage({ type: "done", id: this.id } satisfies PlaybackEvent);
    }
    return true;
  }
}

registerProcessor("playback", PlaybackProcessor);
