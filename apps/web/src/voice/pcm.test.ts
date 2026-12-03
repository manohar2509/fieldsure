import { describe, expect, it } from "vitest";
import {
  bytesToInt16,
  floatToInt16,
  FrameChunker,
  int16ToBytes,
  int16ToFloat,
  StreamResampler,
} from "./pcm";

describe("float and int16 conversion", () => {
  it("maps the ends of the range and clips beyond it", () => {
    expect([...floatToInt16(Float32Array.from([0, 1, -1, 2, -2]))]).toEqual([
      0, 32767, -32768, 32767, -32768,
    ]);
  });

  it("round-trips within one step", () => {
    const original = Float32Array.from([0.25, -0.5, 0.123]);
    const back = int16ToFloat(floatToInt16(original));
    original.forEach((v, i) => expect(Math.abs((back[i] ?? 0) - v)).toBeLessThan(1 / 16384));
  });
});

describe("bytes", () => {
  it("writes little endian and reads it back", () => {
    const samples = Int16Array.from([1, -2, 300]);
    const bytes = int16ToBytes(samples);
    expect([...new Uint8Array(bytes)]).toEqual([1, 0, 254, 255, 44, 1]);
    expect([...bytesToInt16(bytes)]).toEqual([1, -2, 300]);
  });

  it("drops a stray odd byte", () => {
    expect(bytesToInt16(new Uint8Array([1, 0, 9]).buffer)).toHaveLength(1);
  });
});

describe("StreamResampler", () => {
  const ramp = (n: number) => Float32Array.from({ length: n }, (_, i) => i / n);

  it("halves the length when going from 48 kHz to 24 kHz", () => {
    const out = new StreamResampler(48000, 24000).process(ramp(480));
    expect(Math.abs(out.length - 240)).toBeLessThanOrEqual(1);
  });

  it("gives the same signal whether the input comes whole or in pieces", () => {
    const input = ramp(480);
    const whole = new StreamResampler(48000, 16000).process(input);
    const pieces = new StreamResampler(48000, 16000);
    const joined = [
      ...pieces.process(input.slice(0, 100)),
      ...pieces.process(input.slice(100, 333)),
      ...pieces.process(input.slice(333)),
    ];
    expect(joined.length).toBe(whole.length);
    whole.forEach((v, i) => expect(joined[i]).toBeCloseTo(v, 5));
  });

  it("passes audio through when the rates match", () => {
    const input = ramp(10);
    expect(new StreamResampler(16000, 16000).process(input)).toBe(input);
  });
});

describe("FrameChunker", () => {
  it("emits whole frames and keeps the remainder for next time", () => {
    const chunker = new FrameChunker(4);
    expect(chunker.push(Int16Array.from([1, 2, 3]))).toEqual([]);
    const frames = chunker.push(Int16Array.from([4, 5, 6, 7, 8, 9]));
    expect(frames.map((f) => [...f])).toEqual([
      [1, 2, 3, 4],
      [5, 6, 7, 8],
    ]);
    expect(chunker.push(Int16Array.from([10, 11, 12])).map((f) => [...f])).toEqual([
      [9, 10, 11, 12],
    ]);
  });
});
