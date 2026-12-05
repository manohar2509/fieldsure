import { copyFor, type Copy } from "../../core/copy";
import type { VoiceState } from "../../voice/voiceState";
import { Icon, type IconName } from "./Icon";

export type LiveStateName =
  | "connecting"
  | "micOff"
  | "listening"
  | "hearing"
  | "checking"
  | "speaking"
  | "waiting"
  | "readback"
  | "reconnecting"
  | "failed";

// What the screen knows besides the voice reducer. Every flag comes from a real signal (the
// voice detector, a tool in flight, the draft phase). Nothing here is decorative.
export interface LiveStateInput {
  voice: VoiceState;
  /** The voice detector hears the technician right now. */
  userSpeaking?: boolean;
  /** The server is working on the last request (a tool call is in flight). */
  checking?: boolean;
  /** The draft is waiting for a manager. */
  waitingForManager?: boolean;
  /** A confirmation window is open and armed. */
  readback?: boolean;
}

// Which of the ten states the voice session is in. The order is the order of precedence: a
// failure beats everything, the read-back beats a wait, and so on.
export function liveStateOf({
  voice,
  userSpeaking,
  checking,
  waitingForManager,
  readback,
}: LiveStateInput): LiveStateName {
  if (voice.reconnecting) return "reconnecting";
  if (voice.gaveUp || (voice.connection === "closed" && voice.errorCode !== null)) return "failed";
  if (voice.connection === "connecting") return "connecting";
  if (voice.connection !== "open") {
    return waitingForManager ? "waiting" : "micOff";
  }
  if (readback) return "readback";
  if (waitingForManager) return "waiting";
  if (voice.modelSpeaking) return "speaking";
  if (userSpeaking || voice.pttHeld) return "hearing";
  if (checking) return "checking";
  return "listening";
}

// One name and boolean helpers, so screens never compare strings.
export function liveStateFlags(name: LiveStateName, voice?: VoiceState) {
  return {
    name,
    isListening: name === "listening" || name === "hearing",
    isBusy:
      name === "checking" ||
      name === "speaking" ||
      name === "connecting" ||
      name === "reconnecting" ||
      name === "waiting",
    isBlocked: name === "failed",
    isFinished: name === "micOff" && voice?.sessionControl === "end",
  };
}

const ICON: Record<LiveStateName, IconName> = {
  connecting: "ring",
  micOff: "micOff",
  listening: "mic",
  hearing: "hearing",
  checking: "dots",
  speaking: "speaker",
  waiting: "clock",
  readback: "checkRing",
  reconnecting: "ringBroken",
  failed: "warning",
};

// The colour role of each state: accent, amber, teal, green, red or muted.
export const TONE: Record<LiveStateName, "muted" | "accent" | "warn" | "speak" | "go" | "stop"> = {
  connecting: "muted",
  micOff: "muted",
  listening: "accent",
  hearing: "accent",
  checking: "warn",
  speaking: "speak",
  waiting: "warn",
  readback: "go",
  reconnecting: "warn",
  failed: "stop",
};

export function liveStateWord(name: LiveStateName, copy: Copy): string {
  const ui = copy.ui;
  return {
    connecting: ui.liveConnecting,
    micOff: ui.liveMicOff,
    listening: ui.liveListening,
    hearing: ui.liveHearing,
    checking: ui.liveChecking,
    speaking: ui.liveSpeaking,
    waiting: ui.liveWaiting,
    readback: ui.liveReadback,
    reconnecting: ui.liveReconnecting,
    failed: ui.liveFailed,
  }[name];
}

// The live state: an icon, a word and a colour. Listening and speaking differ by icon and word
// too, so they are still told apart with the sound off and the colours removed. A band on the
// technician screen, a small dot (`compact`) in other headers. `level` (0 to 1) is the real
// microphone level and only moves the ring of the listening state.
export function LiveState({
  state,
  copy = copyFor("en"),
  compact = false,
  level = 0,
  waitingSeconds,
  announce = true,
}: {
  state: LiveStateName;
  copy?: Copy;
  compact?: boolean;
  level?: number;
  waitingSeconds?: number;
  /** Set false for a decorative copy (the first page example): no live region. */
  announce?: boolean;
}) {
  const flags = liveStateFlags(state);
  const word = liveStateWord(state, copy);
  const steps = Math.min(3, Math.max(0, Math.round(level * 3)));
  return (
    <div
      className={`live-state live-${TONE[state]}${compact ? " live-compact" : ""}`}
      data-state={state}
      data-level={state === "listening" ? steps : undefined}
      data-busy={flags.isBusy || undefined}
      role={announce ? "status" : undefined}
      aria-live={announce ? "polite" : undefined}
    >
      <span className={`live-icon live-icon-${state}`} aria-hidden="true">
        <Icon name={ICON[state]} size={compact ? 16 : 24} />
      </span>
      <span className="live-word">{word}</span>
      {state === "waiting" && waitingSeconds !== undefined && (
        <span className="live-seconds" aria-hidden="true">
          {formatSeconds(waitingSeconds)}
        </span>
      )}
    </div>
  );
}

function formatSeconds(total: number): string {
  const s = Math.max(0, Math.floor(total));
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
}
