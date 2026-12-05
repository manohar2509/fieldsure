// What the /tech screen shows about the voice session. A plain reducer, so every case is a test.

import type { MicKind } from "./micError";
import type { ServerMessage, VoiceMode } from "./protocol";

export interface TranscriptLine {
  role: "user" | "model";
  text: string;
  finished: boolean;
  // When the words arrived, in milliseconds. Set where the message is received, not in the reducer.
  at?: number;
}

export interface VoiceState {
  sessionControl: "pause" | "end" | null;
  sessionReason: string | null;
  connection: "idle" | "connecting" | "open" | "closed";
  mode: VoiceMode;
  modePending: boolean;
  pttHeld: boolean;
  modelSpeaking: boolean;
  interrupted: boolean;
  tapReason: string | null;
  // Milliseconds from the end of the last spoken turn to the first agent audio.
  latencyMs: number | null;
  // The last thing the server refused, with the words heard just before it.
  refusal: { code: string; heard: string } | null;
  transcript: TranscriptLine[];
  error: string | null;
  // Why the session failed, in a form the screen can put in the user's language.
  errorCode: ErrorKind | null;
  // The socket dropped and a new one is being tried. `gaveUp` is set when the tries ran out.
  reconnecting: boolean;
  gaveUp: boolean;
}

export type ErrorKind = MicKind | "network" | "server";

export const initialVoiceState: VoiceState = {
  sessionControl: null,
  sessionReason: null,
  connection: "idle",
  mode: "listening",
  modePending: false,
  pttHeld: false,
  modelSpeaking: false,
  interrupted: false,
  tapReason: null,
  latencyMs: null,
  refusal: null,
  transcript: [],
  error: null,
  errorCode: null,
  reconnecting: false,
  gaveUp: false,
};

export type VoiceAction =
  | { type: "connecting" }
  | { type: "open" }
  | { type: "closed"; error?: string; code?: ErrorKind }
  | { type: "reconnecting" }
  | { type: "gave_up" }
  | { type: "server"; message: ServerMessage; at?: number }
  | { type: "playback_started" }
  | { type: "playback_done" }
  | { type: "barge_in" }
  | { type: "ptt"; held: boolean }
  | { type: "mode"; mode: VoiceMode }
  | { type: "mode_pending"; pending: boolean };

const MAX_TRANSCRIPT_LINES = 12;

function addTranscript(lines: TranscriptLine[], next: TranscriptLine): TranscriptLine[] {
  const last = lines[lines.length - 1];
  const replace = last && !last.finished && last.role === next.role;
  // The server sends a finished marker such as "<no speech>" as empty text: show nothing.
  if (next.finished && next.text.trim() === "") return replace ? lines.slice(0, -1) : lines;
  return [...(replace ? lines.slice(0, -1) : lines), next].slice(-MAX_TRANSCRIPT_LINES);
}

export function voiceReducer(state: VoiceState, action: VoiceAction): VoiceState {
  switch (action.type) {
    case "connecting":
      return { ...initialVoiceState, connection: "connecting", reconnecting: state.reconnecting };
    case "open":
      return {
        ...state,
        connection: "open",
        error: null,
        errorCode: null,
        reconnecting: false,
        gaveUp: false,
      };
    case "reconnecting":
      return { ...state, connection: "closed", reconnecting: true, gaveUp: false };
    case "gave_up":
      return { ...state, connection: "closed", reconnecting: false, gaveUp: true };
    case "closed":
      return {
        ...state,
        connection: "closed",
        reconnecting: false,
        gaveUp: false,
        pttHeld: false,
        modelSpeaking: false,
        error: action.error ?? state.error,
        errorCode: action.code ?? state.errorCode,
      };
    case "playback_started":
      return { ...state, modelSpeaking: true, interrupted: false };
    case "playback_done":
      return { ...state, modelSpeaking: false };
    case "barge_in":
      return { ...state, modelSpeaking: false, interrupted: true };
    case "ptt":
      return { ...state, pttHeld: action.held };
    case "mode_pending":
      return { ...state, modePending: action.pending };
    case "mode":
      return { ...state, mode: action.mode, pttHeld: false };
    case "server": {
      const message = action.message;
      switch (message.type) {
        case "ready":
          return state; // VoiceSession emits open after validating this connection's ready.
        case "session_control":
          return {
            ...state,
            connection: "closed",
            sessionControl: message.action,
            sessionReason: message.reason ?? null,
            reconnecting: false,
            gaveUp: false,
            pttHeld: false,
            modelSpeaking: false,
            tapReason: null,
          };
        case "playback":
          return {
            ...state,
            tapReason: null,
            modelSpeaking: false,
            interrupted: false,
            error: null,
            errorCode: null,
          };
        case "mode":
          return { ...state, mode: message.mode, pttHeld: false };
        case "flush":
          return { ...state, modelSpeaking: false, interrupted: true };
        case "refusal":
          return { ...state, refusal: { code: message.code, heard: message.heard } };
        case "latency":
          return { ...state, latencyMs: message.ms };
        case "show_tap":
          return { ...state, tapReason: message.reason };
        case "transcript":
          return {
            ...state,
            // The technician answered, so the "not sure" or "blocked" notice has done its job.
            refusal:
              message.role === "user" && message.finished && message.text ? null : state.refusal,
            transcript: addTranscript(state.transcript, {
              role: message.role,
              text: message.text,
              finished: message.finished,
              ...(action.at === undefined ? {} : { at: action.at }),
            }),
          };
        case "error":
          return { ...state, error: message.message, errorCode: "server" };
      }
    }
  }
}

// Which line of the catalogue describes the microphone right now.
export type MicKey =
  "off" | "blocked" | "connecting" | "listening" | "speaking" | "interrupted" | "ptt" | "pttHeld";

export const MIC_PROBLEMS: ErrorKind[] = ["permission", "insecure", "no_mic", "mic_lost"];

export function micKey(state: VoiceState): MicKey {
  if (state.connection === "connecting") return "connecting";
  if (state.connection !== "open") {
    return state.errorCode !== null && MIC_PROBLEMS.includes(state.errorCode) ? "blocked" : "off";
  }
  if (state.interrupted) return "interrupted";
  if (state.modelSpeaking) return "speaking";
  if (state.mode === "ptt") return state.pttHeld ? "pttHeld" : "ptt";
  return "listening";
}
