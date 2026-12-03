// How loud the microphone is right now, as a small whole number the screen can draw. It is fed
// by the captured frames and only read by the screen: it never sends or plays anything.

export const LEVEL_STEPS = 8;
const FLOOR_DB = -55; // room noise on a phone sits just above this
const CEILING_DB = -15; // close, loud speech
const DECAY = 0.8; // per 20 ms frame: bars fall slowly, rise at once

export function frameLevel(samples: Int16Array): number {
  if (samples.length === 0) return 0;
  let sum = 0;
  for (const s of samples) sum += (s / 0x8000) ** 2;
  const db = 20 * Math.log10(Math.sqrt(sum / samples.length) || 1e-9);
  return Math.min(1, Math.max(0, (db - FLOOR_DB) / (CEILING_DB - FLOOR_DB)));
}

export interface LevelStore {
  get(): number;
  push(raw: number): void;
  reset(): void;
  subscribe(listener: () => void): () => void;
}

export function createLevelStore(): LevelStore {
  let smooth = 0;
  let step = 0;
  const listeners = new Set<() => void>();
  const update = () => {
    const next = Math.round(smooth * LEVEL_STEPS);
    if (next === step) return;
    step = next;
    listeners.forEach((listener) => listener());
  };
  return {
    get: () => step,
    push(raw) {
      smooth = Math.max(raw, smooth * DECAY);
      update();
    },
    reset() {
      smooth = 0;
      update();
    },
    subscribe(listener) {
      listeners.add(listener);
      return () => listeners.delete(listener);
    },
  };
}

export const micLevel = createLevelStore();
