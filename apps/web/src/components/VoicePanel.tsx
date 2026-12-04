import { useRef, useState } from "react";
import type { Copy } from "../core/copy";
import type { VoiceHandle } from "../voice/useVoice";
import { micKey } from "../voice/voiceState";
import { ActionBar } from "./tech/ActionBar";

// A press shorter than this is a tap: it starts talking and the next tap sends. A longer press is
// a hold: letting go sends. Both use the same two socket messages, ptt_start and ptt_stop.
export const TAP_MS = 350;

export function voiceStatus(voice: VoiceHandle, copy: Copy): string {
  if (voice.state.sessionControl)
    return voice.state.sessionControl === "pause" ? copy.paused : copy.ended;
  return copy.connection[micKey(voice.state)];
}

function TalkButton({ voice, copy }: { voice: VoiceHandle; copy: Copy }) {
  const [latched, setLatched] = useState(false);
  const pressedAt = useRef<number | null>(null);
  const wasLatched = useRef(false);

  function down() {
    if (pressedAt.current !== null) return;
    pressedAt.current = Date.now();
    wasLatched.current = latched;
    if (!latched) voice.pttDown();
  }

  function up() {
    const started = pressedAt.current;
    if (started === null) return;
    pressedAt.current = null;
    if (wasLatched.current) {
      setLatched(false);
      voice.pttUp();
    } else if (Date.now() - started < TAP_MS) {
      setLatched(true);
    } else {
      voice.pttUp();
    }
  }

  const talking = latched || voice.state.pttHeld;
  return (
    <>
      <p className="muted noisy-hint">{latched ? copy.talkingHint : copy.noisyHint}</p>
      <button
        type="button"
        className={`primary ${talking ? "stop" : "go"} talk`}
        aria-pressed={talking}
        onPointerDown={down}
        onPointerUp={up}
        onPointerCancel={up}
        onPointerLeave={() => {
          if (!wasLatched.current && !latched) up();
        }}
        onKeyDown={(event) => {
          if ((event.key === " " || event.key === "Enter") && !event.repeat) down();
        }}
        onKeyUp={(event) => {
          if (event.key === " " || event.key === "Enter") up();
        }}
      >
        {latched ? copy.talking : copy.holdToTalk}
      </button>
    </>
  );
}

// The bottom bar while the job is on screen and no other decision is pending: start, stop, or the
// one big talk button in a noisy place.
export function VoiceBar({
  voice,
  copy,
  workOrderId,
}: {
  voice: VoiceHandle;
  copy: Copy;
  workOrderId: string;
}) {
  const { state } = voice;
  if (!voice.active) {
    return (
      <ActionBar>
        {state.gaveUp && <p className="error">{copy.reconnectFailed}</p>}
        <button type="button" className="primary go" onClick={() => voice.start(workOrderId)}>
          {state.gaveUp ? copy.tryAgain : copy.start}
        </button>
      </ActionBar>
    );
  }
  const ptt = state.mode === "ptt" && state.connection === "open";
  return (
    <ActionBar>
      {ptt && <TalkButton voice={voice} copy={copy} />}
      <button type="button" className={ptt ? "stop-small" : "primary stop"} onClick={voice.stop}>
        {copy.stop}
      </button>
    </ActionBar>
  );
}
