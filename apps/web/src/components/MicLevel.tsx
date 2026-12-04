import { useSyncExternalStore } from "react";
import type { Copy } from "../core/copy";
import { LEVEL_STEPS, micLevel } from "../voice/micLevel";
import { micKey, type VoiceState } from "../voice/voiceState";
import { Icon } from "./ui/Icon";

// A calm microphone level bar and one state line, so a technician sees at once that the phone
// hears them. It only reads the level the capture already measures: it never sends or plays
// anything. The header names the plain states (listening, speaking, blocked); this adds
// "hearing you" and "waiting for the manager". Styles are inline so the bar does not depend on the shared stylesheet.

// Bars at or above this step mean the technician is speaking, not just room noise.
const HEARING_STEP = 3;

export function micStatusKey(
  state: VoiceState,
  level: number,
  waitingForManager: boolean,
): keyof Copy["connection"] {
  const key = micKey(state);
  if (key === "listening") {
    if (waitingForManager) return "waiting";
    if (level >= HEARING_STEP) return "hearing";
  }
  return key;
}

export function MicLevel({
  state,
  copy,
  waitingForManager = false,
}: {
  state: VoiceState;
  copy: Copy;
  waitingForManager?: boolean;
}) {
  const level = useSyncExternalStore(micLevel.subscribe, micLevel.get);
  const capturing = state.connection === "open";
  const shown = capturing ? level : 0;
  const key = micStatusKey(state, shown, waitingForManager);
  const status = copy.connection[key];
  return (
    <div className={`mic-level${capturing ? " on" : ""}`}>
      <span className="mic-level-status" role="status">
        <span className="mic-level-icon" aria-hidden="true">
          <Icon name="mic" size={16} />
        </span>
        <span>{key === "hearing" || key === "waiting" ? status : ""}</span>
      </span>
      <div
        className="mic-level-bars"
        role="meter"
        aria-label={copy.micLevel}
        aria-valuemin={0}
        aria-valuemax={LEVEL_STEPS}
        aria-valuenow={shown}
        aria-valuetext={status}
      >
        {Array.from({ length: LEVEL_STEPS }, (_, i) => (
          <span
            key={i}
            aria-hidden="true"
            className={`mic-level-bar${i < shown ? " active" : ""}`}
            style={{ height: `${6 + i * 3}px` }}
          />
        ))}
      </div>
    </div>
  );
}
