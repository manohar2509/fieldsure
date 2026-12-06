// A number that goes up when a screen should load its figures again. Three things raise it: an
// event from the stream, a resync after the stream was lost, and a plain timer. The timer is the
// rule that stops a lost event from leaving old figures on screen: at most `RESYNC_MS` after the
// last load, the figures are asked for again, and also when the tab becomes visible again.

import { useEffect, useReducer } from "react";
import { useCoreEvents, type StreamStatus } from "../hooks";
import { shouldReload } from "./liveRefresh";
import type { CoreEvent } from "./sse";

export const RESYNC_MS = 60_000;

export function useLiveTick(onEvent?: (event: CoreEvent) => void): {
  tick: number;
  status: StreamStatus;
  reload(): void;
} {
  const [tick, bump] = useReducer((n: number) => n + 1, 0);
  const status = useCoreEvents({
    onEvent: (event) => {
      onEvent?.(event);
      if (shouldReload(event)) bump();
    },
    onResync: bump,
  });
  useEffect(() => {
    const timer = setInterval(
      () => {
        if (document.visibilityState !== "hidden") bump();
      },
      RESYNC_MS - Math.floor(Math.random() * 15_000),
    );
    const onVisible = () => {
      if (document.visibilityState === "visible") bump();
    };
    document.addEventListener("visibilitychange", onVisible);
    return () => {
      clearInterval(timer);
      document.removeEventListener("visibilitychange", onVisible);
    };
  }, []);
  return { tick, status, reload: bump };
}
