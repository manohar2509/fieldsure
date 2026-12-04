import { useSyncExternalStore } from "react";
import type { Copy } from "../core/copy";
import { LEVEL_STEPS, micLevel } from "../voice/micLevel";
import { micKey, type VoiceState } from "../voice/voiceState";
import { Icon } from "./ui/Icon";

// The one voice indicator on the job screen: a mic badge whose colour and motion say the state,
// the state in words, and a level meter. It only reads the level the capture already measures:
// it never sends or plays anything. Styles are in tech.css.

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
  statusText,
}: {
  state: VoiceState;
  copy: Copy;
  waitingForManager?: boolean;
  statusText?: string;
}) {
  const level = useSyncExternalStore(micLevel.subscribe, micLevel.get);
  const capturing = state.connection === "open";
  const shown = capturing ? level : 0;
  const key = micStatusKey(state, shown, waitingForManager);
  const status = statusText ?? copy.connection[key];
  return (
    <div className={`mic-level${capturing ? " on" : ""}`} data-state={key}>
      <span className="mic-level-badge" aria-hidden="true">
        <Icon name="mic" size={24} />
      </span>
      <span className="mic-level-status" role="status">
        {status}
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
