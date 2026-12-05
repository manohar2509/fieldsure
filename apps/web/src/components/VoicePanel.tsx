import { useRef, useState } from "react";
import type { Copy } from "../core/copy";
import type { VoiceHandle } from "../voice/useVoice";
import { ActionBar } from "./tech/ActionBar";

// A press shorter than this is a tap: it starts talking and the next tap sends. A longer press is
// a hold: letting go sends. Both use the same two socket messages, ptt_start and ptt_stop.
export const TAP_MS = 350;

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

  function cancel() {
    pressedAt.current = null;
    wasLatched.current = false;
    setLatched(false);
    voice.pttUp();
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
        onPointerCancel={cancel}
        onBlur={cancel}
        onPointerLeave={() => {
          if (pressedAt.current !== null) cancel();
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
        <button type="button" className="primary go" onClick={() => voice.start(workOrderId)}>
          {state.gaveUp
            ? copy.tryAgain
            : state.sessionControl === "pause"
              ? copy.job.resume
              : copy.start}
        </button>
      </ActionBar>
    );
  }
  const ptt = state.mode === "ptt" && state.connection === "open" && !state.modePending;
  return (
    <ActionBar>
      {state.modePending && <p role="status">{copy.modeSwitching}</p>}
      {ptt && <TalkButton voice={voice} copy={copy} />}
      <button type="button" className={ptt ? "stop-small" : "primary stop"} onClick={voice.stop}>
        {copy.stop}
      </button>
    </ActionBar>
  );
}
