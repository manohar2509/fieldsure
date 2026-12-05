// Per-device preferences. They live in localStorage in Release 1 and nothing else reads them;
// every access is guarded, because storage can be missing or blocked.

import { useSyncExternalStore } from "react";
import { DEFAULT_SCRIPT, asLang, type Lang, type Script } from "./copy";

export interface Prefs {
  micMode: "listening" | "ptt";
  sound: boolean;
  vibration: boolean;
  noisyPlace: boolean;
  brightSun: boolean;
  // How Hindi and Telugu screens are written. Only this phone; the spoken language is on the server.
  script: Script;
  // The language of the sign-in page on this phone, before anyone is signed in.
  loginLang: Lang;
}

export const DEFAULT_PREFS: Prefs = {
  micMode: "listening",
  sound: true,
  vibration: true,
  noisyPlace: false,
  brightSun: false,
  script: DEFAULT_SCRIPT,
  loginLang: "en",
};

const KEY = "fieldsure.prefs";
const listeners = new Set<() => void>();
let current: Prefs | null = null;

function read(): Prefs {
  try {
    const raw = localStorage.getItem(KEY);
    if (raw) {
      const parsed = JSON.parse(raw) as Partial<Prefs>;
      return {
        micMode: parsed.micMode === "ptt" ? "ptt" : "listening",
        sound: parsed.sound ?? DEFAULT_PREFS.sound,
        vibration: parsed.vibration ?? DEFAULT_PREFS.vibration,
        noisyPlace: parsed.noisyPlace ?? DEFAULT_PREFS.noisyPlace,
        brightSun: parsed.brightSun ?? DEFAULT_PREFS.brightSun,
        script: parsed.script === "roman" ? "roman" : DEFAULT_SCRIPT,
        loginLang: asLang(parsed.loginLang),
      };
    }
  } catch {
    // Storage is unavailable or the value is damaged: use the defaults.
  }
  return DEFAULT_PREFS;
}

export function getPrefs(): Prefs {
  current ??= read();
  return current;
}

export function setPrefs(change: Partial<Prefs>): void {
  current = { ...getPrefs(), ...change };
  try {
    localStorage.setItem(KEY, JSON.stringify(current));
  } catch {
    // The choice still holds for this page load.
  }
  listeners.forEach((listener) => listener());
}

// Forget what was read, so the next read goes to storage again. For tests.
export function resetPrefsCache(): void {
  current = null;
  listeners.forEach((listener) => listener());
}

export function usePrefs(): Prefs {
  return useSyncExternalStore(
    (listener) => {
      listeners.add(listener);
      return () => listeners.delete(listener);
    },
    getPrefs,
    () => DEFAULT_PREFS,
  );
}

// "First run done" is remembered per person on this device.
const firstRunKey = (userId: string) => `fieldsure.firstRun.${userId}`;

export function firstRunDone(userId: string): boolean {
  try {
    return localStorage.getItem(firstRunKey(userId)) === "1";
  } catch {
    return true;
  }
}

export function markFirstRunDone(userId: string): void {
  try {
    localStorage.setItem(firstRunKey(userId), "1");
  } catch {
    // Without storage the walk-through shows again next time. That is acceptable.
  }
}
