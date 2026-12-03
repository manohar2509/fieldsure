// The voice session of one screen: its state, the controls, and the reconnect rule. If the socket
// drops while the person did not press Stop, a new session is tried for the same job after 1, 2,
// 4, 8, 16 and 30 seconds, only while the page is visible. After the last try it gives up and the
// screen offers one button. A microphone that is refused, missing or hidden by an insecure page is never retried. Each try is a brand new session
// on the server, so an old confirmation window is never reused.

import { useCallback, useEffect, useReducer, useRef } from "react";
import { getPrefs } from "../core/prefs";
import { useServices, type VoiceController } from "../services";
import {
  initialVoiceState,
  voiceReducer,
  type ErrorKind,
  type VoiceAction,
  type VoiceState,
} from "./voiceState";

// Trying again cannot fix these: the person has to change something first.
const NO_RETRY: ErrorKind[] = ["permission", "insecure", "no_mic"];

export const RECONNECT_DELAYS_MS = [1000, 2000, 4000, 8000, 16000, 30000] as const;

export interface VoiceHandle {
  state: VoiceState;
  // True while a session is connecting, open, or being re-established.
  active: boolean;
  start(workOrderId: string): void;
  stop(): void;
  pttDown(): void;
  pttUp(): void;
  setMode(mode: "listening" | "ptt"): void;
}

export function useVoice(): VoiceHandle {
  const services = useServices();
  const [state, dispatch] = useReducer(voiceReducer, initialVoiceState);
  const controller = useRef<VoiceController | null>(null);
  const job = useRef<string | null>(null);
  const attempt = useRef(0);
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const wanted = useRef(false);
  const dead = useRef(false);

  const clearTimer = useCallback(() => {
    if (timer.current) clearTimeout(timer.current);
    timer.current = null;
  }, []);

  const connectRef = useRef<() => void>(() => undefined);

  const schedule = useCallback(() => {
    clearTimer();
    const delay = RECONNECT_DELAYS_MS[attempt.current];
    if (delay === undefined) {
      wanted.current = false;
      dispatch({ type: "gave_up" });
      return;
    }
    attempt.current += 1;
    dispatch({ type: "reconnecting" });
    const run = () => {
      if (!wanted.current) return;
      if (document.visibilityState === "hidden") {
        const onVisible = () => {
          document.removeEventListener("visibilitychange", onVisible);
          run();
        };
        document.addEventListener("visibilitychange", onVisible);
        return;
      }
      connectRef.current();
    };
    timer.current = setTimeout(run, delay);
  }, [clearTimer]);

  const connect = useCallback(() => {
    if (!services || !job.current || dead.current) return;
    controller.current?.stop();
    const next = services.createVoice(job.current, (action: VoiceAction) => {
      if (dead.current || controller.current !== next) return;
      dispatch(action);
      if (action.type === "open") {
        attempt.current = 0;
        if (getPrefs().noisyPlace) next.setMode("ptt");
      }
      if (
        action.type === "closed" &&
        wanted.current &&
        !(action.code && NO_RETRY.includes(action.code))
      )
        schedule();
    });
    controller.current = next;
    void next.start();
  }, [services, schedule]);

  useEffect(() => {
    connectRef.current = connect;
  }, [connect]);

  const stop = useCallback(() => {
    wanted.current = false;
    attempt.current = 0;
    clearTimer();
    controller.current?.stop();
    controller.current = null;
    dispatch({ type: "closed" });
  }, [clearTimer]);

  const start = useCallback(
    (workOrderId: string) => {
      clearTimer();
      job.current = workOrderId;
      wanted.current = true;
      attempt.current = 0;
      connect();
    },
    [clearTimer, connect],
  );

  useEffect(() => {
    dead.current = false;
    return () => {
      dead.current = true;
      wanted.current = false;
      clearTimer();
      controller.current?.stop();
    };
  }, [clearTimer]);

  return {
    state,
    active: state.reconnecting || state.connection === "connecting" || state.connection === "open",
    start,
    stop,
    pttDown: () => controller.current?.pttDown(),
    pttUp: () => controller.current?.pttUp(),
    setMode: (mode) => controller.current?.setMode(mode),
  };
}
