// What the /tech screen shows about the voice session. A plain reducer, so every case is a test.

import type { ServerMessage, VoiceMode } from "./protocol";

export interface TranscriptLine {
  role: "user" | "model";
  text: string;
  finished: boolean;
}

export interface VoiceState {
  connection: "idle" | "connecting" | "open" | "closed";
  mode: VoiceMode;
  pttHeld: boolean;
  modelSpeaking: boolean;
  interrupted: boolean;
  tapReason: string | null;
  transcript: TranscriptLine[];
  error: string | null;
}

export const initialVoiceState: VoiceState = {
  connection: "idle",
  mode: "listening",
  pttHeld: false,
  modelSpeaking: false,
  interrupted: false,
  tapReason: null,
  transcript: [],
  error: null,
};

export type VoiceAction =
  | { type: "connecting" }
  | { type: "open" }
  | { type: "closed"; error?: string }
  | { type: "server"; message: ServerMessage }
  | { type: "playback_started" }
  | { type: "playback_done" }
  | { type: "barge_in" }
  | { type: "ptt"; held: boolean }
  | { type: "mode"; mode: VoiceMode };

const MAX_TRANSCRIPT_LINES = 12;

function addTranscript(lines: TranscriptLine[], next: TranscriptLine): TranscriptLine[] {
  const last = lines[lines.length - 1];
  const replace = last && !last.finished && last.role === next.role;
  return [...(replace ? lines.slice(0, -1) : lines), next].slice(-MAX_TRANSCRIPT_LINES);
}

export function voiceReducer(state: VoiceState, action: VoiceAction): VoiceState {
  switch (action.type) {
    case "connecting":
      return { ...initialVoiceState, connection: "connecting" };
    case "open":
      return { ...state, connection: "open", error: null };
    case "closed":
      return {
        ...state,
        connection: "closed",
        pttHeld: false,
        modelSpeaking: false,
        error: action.error ?? state.error,
      };
    case "playback_started":
      return { ...state, modelSpeaking: true, interrupted: false };
    case "playback_done":
      return { ...state, modelSpeaking: false };
    case "barge_in":
      return { ...state, modelSpeaking: false, interrupted: true };
    case "ptt":
      return { ...state, pttHeld: action.held };
    case "mode":
      return { ...state, mode: action.mode, pttHeld: false };
    case "server": {
      const message = action.message;
      switch (message.type) {
        case "playback":
          return {
            ...state,
            tapReason: null,
            modelSpeaking: false,
            interrupted: false,
            error: null,
          };
        case "mode":
          return { ...state, mode: message.mode, pttHeld: false };
        case "flush":
          return { ...state, modelSpeaking: false, interrupted: true };
        case "show_tap":
          return { ...state, tapReason: message.reason };
        case "transcript":
          return {
            ...state,
            transcript: addTranscript(state.transcript, {
              role: message.role,
              text: message.text,
              finished: message.finished,
            }),
          };
        case "error":
          return { ...state, error: message.message };
      }
    }
  }
}

export function micLabel(state: VoiceState): string {
  if (state.connection !== "open") return "Microphone off";
  if (state.interrupted) return "Interrupted";
  if (state.modelSpeaking) return "Speaking";
  if (state.mode === "ptt") return state.pttHeld ? "Push to talk: talking" : "Push to talk";
  return "Listening";
}
