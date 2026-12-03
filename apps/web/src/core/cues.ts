// Short cues for moments the technician or manager must notice: a vibration pattern and a short
// tone made with the Web Audio API (no audio files). Every cue is extra: the screen always shows
// the same thing, because iOS Safari has no vibrate and a plant room can be too loud to hear.
// Cues are quieter than speech, can be switched off, and never play a sound over the agent's voice.

import type { Phase } from "./vocab";

export type CueName =
  | "listening"
  | "managerYes"
  | "managerNo"
  | "confirmNow"
  | "saved"
  | "problem"
  | "tick"
  | "arrival";

interface Tone {
  hz: number;
  ms: number;
}

interface CueShape {
  tones: Tone[];
  vibrate: number | number[];
}

export const CUES: Record<CueName, CueShape> = {
  listening: { tones: [{ hz: 660, ms: 70 }], vibrate: 20 },
  managerYes: {
    tones: [
      { hz: 523, ms: 110 },
      { hz: 784, ms: 160 },
    ],
    vibrate: [60, 80, 60],
  },
  managerNo: { tones: [{ hz: 196, ms: 320 }], vibrate: 400 },
  confirmNow: { tones: [{ hz: 880, ms: 120 }], vibrate: 60 },
  saved: {
    tones: [
      { hz: 523, ms: 100 },
      { hz: 659, ms: 100 },
      { hz: 523, ms: 160 },
    ],
    vibrate: [60, 80, 60],
  },
  problem: {
    tones: [
      { hz: 220, ms: 140 },
      { hz: 196, ms: 200 },
    ],
    vibrate: 400,
  },
  tick: { tones: [{ hz: 1000, ms: 40 }], vibrate: [] },
  arrival: {
    tones: [
      { hz: 523, ms: 120 },
      { hz: 784, ms: 180 },
    ],
    vibrate: [60, 80, 60],
  },
};

export interface CueEnv {
  vibrate?: (pattern: number | number[]) => boolean;
  createAudio?: () => AudioContext | null;
}

export interface CueSwitches {
  sound: boolean;
  vibration: boolean;
}

export interface CuePlayer {
  play(name: CueName, options?: { speaking?: boolean }): void;
}

function browserEnv(): CueEnv {
  return {
    vibrate: (pattern) =>
      typeof navigator !== "undefined" && typeof navigator.vibrate === "function"
        ? navigator.vibrate(pattern)
        : false,
    createAudio: () => {
      const Ctor =
        typeof window !== "undefined"
          ? (window.AudioContext ??
            (window as unknown as { webkitAudioContext?: typeof AudioContext }).webkitAudioContext)
          : undefined;
      return Ctor ? new Ctor() : null;
    },
  };
}

export function createCues(switches: () => CueSwitches, env: CueEnv = browserEnv()): CuePlayer {
  let audio: AudioContext | null | undefined;

  function ctx(): AudioContext | null {
    if (audio === undefined) {
      try {
        audio = env.createAudio?.() ?? null;
      } catch {
        audio = null;
      }
    }
    return audio;
  }

  function beep(context: AudioContext, tones: Tone[]) {
    let at = context.currentTime;
    for (const tone of tones) {
      const osc = context.createOscillator();
      const gain = context.createGain();
      osc.frequency.value = tone.hz;
      const end = at + tone.ms / 1000;
      // A short fade in and out avoids clicks. Peak 0.12 sits below the agent's voice.
      gain.gain.setValueAtTime(0, at);
      gain.gain.linearRampToValueAtTime(0.12, at + 0.01);
      gain.gain.linearRampToValueAtTime(0, end);
      osc.connect(gain);
      gain.connect(context.destination);
      osc.start(at);
      osc.stop(end + 0.02);
      at = end + 0.03;
    }
  }

  return {
    play(name, options) {
      const shape = CUES[name];
      const { sound, vibration } = switches();
      try {
        const pattern = shape.vibrate;
        if (vibration && (Array.isArray(pattern) ? pattern.length > 0 : pattern > 0))
          env.vibrate?.(pattern);
        if (sound && !options?.speaking) {
          const context = ctx();
          if (context) {
            void context.resume?.();
            beep(context, shape.tones);
          }
        }
      } catch {
        // A cue that cannot play is never an error for the person.
      }
    },
  };
}

// What the technician's screen looked like, as far as cues care.
export interface CueSnapshot {
  phase: Phase | null;
  confirmationState: string | null;
  lastDecision: string | null;
  voiceOpen: boolean;
  problem: boolean;
}

const AFTER_APPROVAL: Array<Phase | null> = ["APPROVED", "READING_BACK", "AWAITING_CONFIRMATION"];

// The cue for the change from `prev` to `next`, or null. The first snapshot (prev null) never
// cues: opening the page into an existing state is not an event.
export function cueForChange(prev: CueSnapshot | null, next: CueSnapshot): CueName | null {
  if (!prev) return null;
  if (!prev.problem && next.problem) return "problem";
  if (prev.phase === "AWAITING_APPROVAL") {
    if (AFTER_APPROVAL.includes(next.phase)) return "managerYes";
    if (next.phase === "DRAFTING" && next.lastDecision === "rejected") return "managerNo";
  }
  if (prev.phase !== "COMMITTED" && next.phase === "COMMITTED") return "saved";
  if (prev.confirmationState !== "armed" && next.confirmationState === "armed") return "confirmNow";
  if (!prev.voiceOpen && next.voiceOpen) return "listening";
  return null;
}

// A soft tick each second for the last five seconds of an armed window.
export function tickDue(armed: boolean, secondsLeft: number): boolean {
  return armed && secondsLeft >= 1 && secondsLeft <= 5;
}
