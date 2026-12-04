import { useEffect, useMemo, useReducer, useRef, useState, useSyncExternalStore } from "react";
import type { DraftView, JobContext, JobSummary } from "./core/api";
import {
  createCues,
  cueForChange,
  type CueName,
  type CuePlayer,
  type CueSnapshot,
} from "./core/cues";
import { shouldReload } from "./core/liveRefresh";
import { getPrefs } from "./core/prefs";
import { createWakeLock } from "./core/wakeLock";
import type { CoreEvent } from "./core/sse";
import { useServices } from "./services";

export type StreamStatus = "connecting" | "open" | "closed";

// Reads the event stream while the component is mounted. `onEvent` and `onResync` may change on
// every render; the stream is not restarted for that.
export function useCoreEvents(handlers: {
  onEvent?: (event: CoreEvent) => void;
  onResync?: () => void;
}): StreamStatus {
  const services = useServices();
  const [status, setStatus] = useState<StreamStatus>("connecting");
  const latest = useRef(handlers);
  const previousServices = useRef(services);
  useEffect(() => {
    latest.current = handlers;
  });

  useEffect(() => {
    if (!services) return;
    let resyncOnOpen = previousServices.current !== services;
    previousServices.current = services;
    const controller = new AbortController();
    void services.stream(
      {
        onEvent: (event) => latest.current.onEvent?.(event),
        onResync: () => latest.current.onResync?.(),
        onStatus: (next) => {
          setStatus(next);
          // Token renewal replaces the stream while retaining the mounted job.
          // Reload its snapshot to recover events emitted during the rollover gap.
          if (next === "open" && resyncOnOpen) {
            resyncOnOpen = false;
            latest.current.onResync?.();
          }
        },
      },
      controller.signal,
    );
    return () => controller.abort();
  }, [services]);

  return status;
}

// A counter that goes up whenever the screen should reload: a relevant event or a resync.
export function useReloadTick(): { tick: number; status: StreamStatus } {
  const [tick, bump] = useReducer((n: number) => n + 1, 0);
  const status = useCoreEvents({
    onEvent: (event) => {
      if (shouldReload(event)) bump();
    },
    onResync: bump,
  });
  return { tick, status };
}

interface Loaded<T> {
  key: string;
  data: T | null;
  error: string | null;
}

// Loads one thing for `key` and loads it again when `tick` changes. The previous data stays on
// screen while the new data is on its way.
export function useResource<T>(
  key: string | null,
  load: () => Promise<T>,
  tick: number,
): { data: T | null; error: string | null } {
  const [state, setState] = useState<Loaded<T> | null>(null);
  const loadRef = useRef(load);
  useEffect(() => {
    loadRef.current = load;
  });

  useEffect(() => {
    if (key === null) return;
    let cancelled = false;
    loadRef
      .current()
      .then((data) => !cancelled && setState({ key, data, error: null }))
      .catch((error: unknown) => {
        if (cancelled) return;
        const message = error instanceof Error ? error.message : "Could not load this.";
        setState((old) => ({ key, data: old?.key === key ? old.data : null, error: message }));
      });
    return () => {
      cancelled = true;
    };
  }, [key, tick]);

  const current = state && state.key === key ? state : null;
  return { data: current?.data ?? null, error: current?.error ?? null };
}

export function useJobs(tick: number) {
  const services = useServices();
  return useResource<JobSummary[]>(
    services ? "jobs" : null,
    () => (services as NonNullable<typeof services>).api.listJobs(),
    tick,
  );
}

export function useDraft(draftId: string | null | undefined, tick: number) {
  const services = useServices();
  return useResource<DraftView>(
    services && draftId ? draftId : null,
    () => (services as NonNullable<typeof services>).api.getDraft(draftId as string),
    tick,
  );
}

export function useJobContext(workOrderId: string | null, tick: number) {
  const services = useServices();
  return useResource<JobContext>(
    services && workOrderId ? workOrderId : null,
    () => (services as NonNullable<typeof services>).api.getJob(workOrderId as string),
    tick,
  );
}

// One cue player per screen. It reads the sound and vibration switches each time it plays.
export function useCuePlayer(): CuePlayer {
  return useMemo(() => createCues(getPrefs), []);
}

// Plays the cue for each change between snapshots. The first snapshot is never a cue.
export function useCueOnChange(snapshot: CueSnapshot, player: CuePlayer, speaking: boolean): void {
  const previous = useRef<CueSnapshot | null>(null);
  const { phase, confirmationState, lastDecision, voiceOpen, problem } = snapshot;
  useEffect(() => {
    const next = { phase, confirmationState, lastDecision, voiceOpen, problem };
    const cue: CueName | null = cueForChange(previous.current, next);
    previous.current = next;
    if (cue) player.play(cue, { speaking });
    // `speaking` is read at the moment of the change, not a reason to play again.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [phase, confirmationState, lastDecision, voiceOpen, problem, player]);
}

// Holds a screen wake lock while `active`. Does nothing where the browser has none.
export function useWakeLock(active: boolean): void {
  useEffect(() => {
    if (!active) return;
    const lock = createWakeLock();
    lock.acquire();
    return () => lock.release();
  }, [active]);
}

// False while the browser says there is no network. A hint for the banner, not a guarantee.
export function useOnline(): boolean {
  return useSyncExternalStore(
    (listener) => {
      window.addEventListener("online", listener);
      window.addEventListener("offline", listener);
      return () => {
        window.removeEventListener("online", listener);
        window.removeEventListener("offline", listener);
      };
    },
    () => navigator.onLine,
    () => true,
  );
}

// Sets the page title while the screen is shown and puts "FieldSure" back after.
export function useDocumentTitle(title: string): void {
  useEffect(() => {
    document.title = title;
    return () => {
      document.title = "FieldSure";
    };
  }, [title]);
}
