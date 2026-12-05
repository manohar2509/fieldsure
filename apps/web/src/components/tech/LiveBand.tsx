import { useSyncExternalStore } from "react";
import type { Copy } from "../../core/copy";
import { seconds } from "../../core/latency";
import { LEVEL_STEPS, micLevel } from "../../voice/micLevel";
import type { VoiceState } from "../../voice/voiceState";
import { Chip } from "../ui/Chip";
import { LiveState, liveStateOf } from "../ui/LiveState";

// Bars at or above this step mean the technician is speaking, not just room noise.
const HEARING_STEP = 3;

// The live state under the header. Every input is a real signal: the voice reducer, the level the
// capture already measures, the draft phase. "Checking" is not passed because the voice socket
// carries no signal for a tool in flight, so it is never guessed.
export function LiveBand({
  voice,
  copy,
  waitingForManager,
  readback,
  waitingSeconds,
}: {
  voice: VoiceState;
  copy: Copy;
  waitingForManager: boolean;
  readback: boolean;
  waitingSeconds?: number;
}) {
  const level = useSyncExternalStore(micLevel.subscribe, micLevel.get);
  const capturing = voice.connection === "open";
  const shown = capturing ? level : 0;
  const state = liveStateOf({
    voice,
    userSpeaking: shown >= HEARING_STEP,
    waitingForManager,
    readback,
  });
  return (
    <div className="live-band">
      <LiveState
        state={state}
        copy={copy}
        level={shown / LEVEL_STEPS}
        waitingSeconds={waitingSeconds}
      />
      {voice.latencyMs !== null && capturing && (
        <Chip tone="info">{copy.replyTime(seconds(voice.latencyMs))}</Chip>
      )}
    </div>
  );
}
