import { useSyncExternalStore } from "react";
import type { Copy } from "../../core/copy";
import { seconds } from "../../core/latency";
import { LEVEL_STEPS, micLevel } from "../../voice/micLevel";
import type { VoiceState } from "../../voice/voiceState";
import { Icon } from "../ui/Icon";
import { LiveState, liveStateOf } from "../ui/LiveState";

// Bars at or above this step mean the technician is speaking, not just room noise.
const HEARING_STEP = 3;

// The live state, one dark strip at the foot of the job header. Every input is a real signal: the
// voice reducer, the level the capture already measures, the draft phase. "Checking" is not
// passed because the voice socket carries no signal for a tool in flight, so it is never guessed.
// On the right: the reply time of the last answer while listening, then the conversation button.
export function LiveBand({
  voice,
  copy,
  waitingForManager,
  readback,
  waitingSeconds,
  messages = 0,
  onChat,
}: {
  voice: VoiceState;
  copy: Copy;
  waitingForManager: boolean;
  readback: boolean;
  waitingSeconds?: number;
  messages?: number;
  onChat?(): void;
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
        <span className="live-reply" aria-label={copy.replyTime(seconds(voice.latencyMs))}>
          {seconds(voice.latencyMs)}
        </span>
      )}
      {onChat && (
        <button
          type="button"
          className="chat-button"
          aria-label={copy.job.chatOpen(messages)}
          onClick={onChat}
        >
          <Icon name="chat" size={16} />
          {messages > 0 && <span className="chat-count">{messages}</span>}
        </button>
      )}
    </div>
  );
}
