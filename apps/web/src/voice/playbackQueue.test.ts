import { describe, expect, it } from "vitest";
import { PlaybackQueue } from "./playbackQueue";

const samples = (...values: number[]) => Float32Array.from(values);
const pull = (queue: PlaybackQueue, n: number) => {
  const out = new Float32Array(n);
  queue.pull(out);
  return [...out];
};

describe("PlaybackQueue", () => {
  it("plays chunks in order and pads with silence", () => {
    const queue = new PlaybackQueue(100, 4);
    queue.push(samples(1, 2, 3));
    queue.push(samples(4, 5));
    expect(pull(queue, 4)).toEqual([1, 2, 3, 4]);
    expect(pull(queue, 4)).toEqual([5, 0, 0, 0]);
  });

  it("aborts on overflow and cannot report a partial read-back as complete", () => {
    const queue = new PlaybackQueue(4, 4);
    queue.push(samples(1, 2, 3));
    expect(queue.push(samples(4, 5, 6))).toBe(false);
    expect(queue.length).toBe(0);
    expect(pull(queue, 4)).toEqual([0, 0, 0, 0]);
    expect(queue.takeDone()).toBe(false);
    expect(queue.push(samples(7))).toBe(false);
    queue.flush();
    expect(queue.push(samples(8))).toBe(true);
    expect(pull(queue, 1)).toEqual([8]);
  });

  it("rejects even a single oversized chunk", () => {
    const queue = new PlaybackQueue(2, 2);
    expect(queue.push(samples(1, 2, 3))).toBe(false);
    expect(queue.length).toBe(0);
  });

  it("empties at once on flush", () => {
    const queue = new PlaybackQueue(100, 4);
    queue.push(samples(1, 2, 3, 4));
    pull(queue, 2);
    queue.flush();
    expect(queue.length).toBe(0);
    expect(pull(queue, 2)).toEqual([0, 0]);
  });

  it("reports the end of playback once, after a grace period of silence", () => {
    const queue = new PlaybackQueue(100, 4);
    queue.push(samples(1, 2));
    pull(queue, 2);
    expect(queue.takeDone()).toBe(false);
    pull(queue, 2);
    expect(queue.takeDone()).toBe(false);
    pull(queue, 2);
    expect(queue.takeDone()).toBe(true);
    pull(queue, 4);
    expect(queue.takeDone()).toBe(false);
  });

  it("does not report an end for a short gap between chunks", () => {
    const queue = new PlaybackQueue(100, 4);
    queue.push(samples(1, 2));
    pull(queue, 2);
    pull(queue, 2);
    queue.push(samples(3, 4));
    pull(queue, 2);
    expect(queue.takeDone()).toBe(false);
  });

  it("reports nothing after a flush with no audio played", () => {
    const queue = new PlaybackQueue(100, 2);
    pull(queue, 4);
    expect(queue.takeDone()).toBe(false);
  });
});
