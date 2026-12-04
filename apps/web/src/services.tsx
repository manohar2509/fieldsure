// What the screens need from the outside world, behind one context so tests can replace it with
// fakes: the typed API, the event stream and the voice session. The token lives in memory only.

import { createContext, useContext, useMemo, type ReactNode } from "react";
import { createApi, type Api } from "./core/api";
import { streamEvents, type StreamHandlers } from "./core/sse";
import { createAudioEngine } from "./voice/audioEngine";
import type { VoiceMode } from "./voice/protocol";
import { VoiceSession } from "./voice/voiceSession";
import type { VoiceAction } from "./voice/voiceState";

export interface VoiceController {
  start(): Promise<void>;
  stop(): void;
  pttDown(): void;
  pttUp(): void;
  setMode(mode: VoiceMode): void;
  tapConfirm(draftId: string, version: number, hash: string): void;
}

export interface Services {
  api: Api;
  stream(handlers: StreamHandlers, signal: AbortSignal): Promise<void>;
  createVoice(workOrderId: string, dispatch: (action: VoiceAction) => void): VoiceController;
}

const ServicesContext = createContext<Services | null>(null);

export const ServicesProvider = ServicesContext.Provider;

export function useServices(): Services | null {
  return useContext(ServicesContext);
}

function voiceUrl(): string {
  const scheme = window.location.protocol === "https:" ? "wss" : "ws";
  return `${scheme}://${window.location.host}/v1/voice`;
}

export function createServices(token: string): Services {
  return {
    api: createApi(token),
    stream: (handlers, signal) => streamEvents(token, handlers, signal),
    createVoice: (workOrderId, dispatch) =>
      new VoiceSession({
        token,
        workOrderId,
        createSocket: () => new WebSocket(voiceUrl()),
        createEngine: createAudioEngine,
        dispatch,
      }),
  };
}

export function ServicesFromToken({
  token,
  identity = token,
  children,
}: {
  token: string;
  identity?: string;
  children: ReactNode;
}) {
  const services = useMemo(() => (token ? createServices(token) : null), [token]);
  // Changing identity must discard cached views and stop the previous voice session.
  return (
    <ServicesProvider key={identity} value={services}>
      {children}
    </ServicesProvider>
  );
}
