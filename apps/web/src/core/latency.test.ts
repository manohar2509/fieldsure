import { describe, expect, it } from "vitest";
import {
  addSample,
  MAX_LATENCY_SAMPLES,
  percentile,
  sampleMs,
  seconds,
  summarise,
} from "./latency";

describe("latency summary", () => {
  it("gives last, median and p90 of the samples", () => {
    const s = summarise([1800, 900, 2500, 1200, 4000, 1500, 1700, 1900, 2000, 3000]);
    expect(s).toEqual({ count: 10, last: 3000, median: 1800, p90: 3000 });
  });

  it("is empty when there are no samples, not zero", () => {
    expect(summarise([])).toBeNull();
  });

  it("p90 shows the slow tail, not the best case", () => {
    const samples = [...Array(9).fill(1000), 9000];
    expect(percentile(samples, 90)).toBe(1000);
    expect(percentile([...samples, 9000], 90)).toBe(9000);
    expect(summarise(samples)?.median).toBe(1000);
  });

  it("formats seconds with one decimal", () => {
    expect(seconds(1800)).toBe("1.8 s");
    expect(seconds(960)).toBe("1.0 s");
  });

  it("reads only a sane number from an event", () => {
    expect(sampleMs({ ms: 1800 })).toBe(1800);
    expect(sampleMs({ ms: "1800" })).toBeNull();
    expect(sampleMs({ ms: -5 })).toBeNull();
    expect(sampleMs({})).toBeNull();
  });

  it("keeps a bounded list", () => {
    let list: number[] = [];
    for (let i = 0; i < MAX_LATENCY_SAMPLES + 20; i++) list = addSample(list, i);
    expect(list).toHaveLength(MAX_LATENCY_SAMPLES);
    expect(list[list.length - 1]).toBe(MAX_LATENCY_SAMPLES + 19);
  });
});
