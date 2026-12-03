import { useEffect, useReducer, useState } from "react";
import type { DraftModel } from "../core/draftModel";
import { useServices, type VoiceController } from "../services";
import { initialVoiceState, micLabel, voiceReducer } from "../voice/voiceState";

interface Props {
  workOrderId: string;
  draft: DraftModel | null;
}

export function VoicePanel({ workOrderId, draft }: Props) {
  const services = useServices();
  const [state, dispatch] = useReducer(voiceReducer, initialVoiceState);
  const [voice, setVoice] = useState<VoiceController | null>(null);

  useEffect(() => () => voice?.stop(), [voice]);

  const active = state.connection === "connecting" || state.connection === "open";

  function start() {
    if (!services) return;
    const next = services.createVoice(workOrderId, dispatch);
    setVoice(next);
    void next.start();
  }

  function stop() {
    voice?.stop();
    setVoice(null);
    dispatch({ type: "closed" });
  }

  return (
    <section className="card" aria-labelledby="voice-heading">
      <h3 id="voice-heading">Voice</h3>
      <p className="mic" role="status">
        {micLabel(state)}
      </p>
      {state.error && (
        <p className="error" role="alert">
          {state.error}
        </p>
      )}
      <div className="row">
        {active ? (
          <button type="button" onClick={stop}>
            Stop
          </button>
        ) : (
          <button type="button" onClick={start}>
            Start talking
          </button>
        )}
      </div>
      <fieldset disabled={state.connection !== "open"}>
        <legend>How the microphone works</legend>
        <label>
          <input
            type="radio"
            name="mode"
            checked={state.mode === "listening"}
            onChange={() => voice?.setMode("listening")}
          />
          Always listening
        </label>
        <label>
          <input
            type="radio"
            name="mode"
            checked={state.mode === "ptt"}
            onChange={() => voice?.setMode("ptt")}
          />
          Push to talk
        </label>
      </fieldset>
      {state.mode === "ptt" && state.connection === "open" && (
        <button
          type="button"
          className="ptt"
          aria-pressed={state.pttHeld}
          onPointerDown={() => voice?.pttDown()}
          onPointerUp={() => voice?.pttUp()}
          onPointerLeave={() => voice?.pttUp()}
          onPointerCancel={() => voice?.pttUp()}
          onKeyDown={(event) => {
            if ((event.key === " " || event.key === "Enter") && !event.repeat) voice?.pttDown();
          }}
          onKeyUp={(event) => {
            if (event.key === " " || event.key === "Enter") voice?.pttUp();
          }}
        >
          Hold to talk
        </button>
      )}
      {state.tapReason !== null && draft && (
        <div className="banner">
          <p>Voice confirmation did not go through. You can confirm this draft by tapping.</p>
          <button
            type="button"
            onClick={() => voice?.tapConfirm(draft.draftId, draft.version, draft.canonicalHash)}
          >
            Confirm version {draft.version}
          </button>
        </div>
      )}
      {state.transcript.length > 0 && (
        <ol className="transcript" aria-label="Conversation">
          {state.transcript.map((line, index) => (
            <li key={index} className={line.role}>
              <span className="muted">{line.role === "user" ? "You" : "FieldSure"}: </span>
              {line.text}
            </li>
          ))}
        </ol>
      )}
    </section>
  );
}
