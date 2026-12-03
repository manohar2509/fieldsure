// Which events make a screen reload its state. The two sample events arrive often and change
// nothing a screen shows from the API.

import type { CoreEvent } from "./sse";

const SAMPLES = new Set(["latency.sample", "cost.sample"]);

export function shouldReload(event: CoreEvent): boolean {
  return !SAMPLES.has(event.event);
}
