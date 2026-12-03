import { describe, expect, it } from "vitest";
import { rms, VoiceDetector } from "./voiceDetector";

const run = (detector: VoiceDetector, levels: number[]) => levels.map((l) => detector.push(l));

describe("VoiceDetector", () => {
  it("starts after enough loud frames in a row", () => {
    const d = new VoiceDetector(0.1, 3, 2);
    expect(run(d, [0.2, 0.2, 0.2])).toEqual([null, null, "start"]);
  });

  it("ignores a short burst", () => {
    const d = new VoiceDetector(0.1, 3, 2);
    expect(run(d, [0.2, 0.2, 0.01, 0.2, 0.2, 0.01])).toEqual([null, null, null, null, null, null]);
  });

  it("ends after a run of quiet frames, and only once", () => {
    const d = new VoiceDetector(0.1, 1, 2);
    expect(run(d, [0.5, 0.01, 0.5, 0.01, 0.01, 0.01])).toEqual([
      "start",
      null,
      null,
      null,
      "end",
      null,
    ]);
  });
});

describe("rms", () => {
  it("is zero for silence and the amplitude for a constant signal", () => {
    expect(rms(new Float32Array(8))).toBe(0);
    expect(rms(new Float32Array(8).fill(0.5))).toBeCloseTo(0.5);
    expect(rms(new Float32Array(0))).toBe(0);
  });
});
