import { useSyncExternalStore } from "react";
import type { Copy } from "../core/copy";
import { LEVEL_STEPS, micLevel } from "../voice/micLevel";
import { micKey, type VoiceState } from "../voice/voiceState";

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
    <div className="mic-level" style={{ display: "grid", gap: "0.35rem", justifyItems: "center" }}>
      <div
        role="meter"
        aria-label={copy.micLevel}
        aria-valuemin={0}
        aria-valuemax={LEVEL_STEPS}
        aria-valuenow={shown}
        aria-valuetext={status}
        style={{ display: "flex", gap: "0.25rem", alignItems: "flex-end", height: "2rem" }}
      >
        {Array.from({ length: LEVEL_STEPS }, (_, i) => (
          <span
            key={i}
            aria-hidden="true"
            style={{
              width: "0.6rem",
              height: `${0.6 + i * 0.2}rem`,
              borderRadius: "0.2rem",
              background: i < shown ? "var(--go)" : "var(--line-soft)",
              transition: "background 80ms linear",
            }}
          />
        ))}
      </div>
      {/* The header already names the plain states; this line adds what the bar shows. */}
      <p className="muted" role="status" style={{ margin: 0, minHeight: "1.5rem" }}>
        {key === "hearing" || key === "waiting" ? status : ""}
      </p>
    </div>
  );
}
