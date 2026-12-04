// Response time: end of the technician's speech to the first agent audio, in milliseconds.
// The screens show the last reply, the median and the 90th percentile. Never a best case.

export interface LatencySummary {
  count: number;
  last: number;
  median: number;
  p90: number;
}

export const MAX_LATENCY_SAMPLES = 200;

// Nearest-rank percentile of a non-empty list.
export function percentile(values: number[], p: number): number {
  const sorted = [...values].sort((a, b) => a - b);
  const rank = Math.max(1, Math.ceil((p / 100) * sorted.length));
  return sorted[rank - 1] as number;
}

export function summarise(samples: number[]): LatencySummary | null {
  if (samples.length === 0) return null;
  return {
    count: samples.length,
    last: samples[samples.length - 1] as number,
    median: percentile(samples, 50),
    p90: percentile(samples, 90),
  };
}

// 1800 becomes "1.8 s".
export function seconds(ms: number): string {
  return `${(ms / 1000).toFixed(1)} s`;
}

// A latency.sample event carries `ms`. Anything else is not a sample.
export function sampleMs(event: { [key: string]: unknown }): number | null {
  const ms = event["ms"];
  return typeof ms === "number" && Number.isFinite(ms) && ms >= 0 ? ms : null;
}

export function addSample(samples: number[], ms: number): number[] {
  return [...samples, ms].slice(-MAX_LATENCY_SAMPLES);
}
