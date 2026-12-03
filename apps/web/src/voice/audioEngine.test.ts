import { afterEach, describe, expect, it, vi } from "vitest";
import { createAudioEngine, type AudioEngineEvents } from "./audioEngine";
import { MicError } from "./micError";

class FakeContext {
  static all: FakeContext[] = [];
  state = "suspended";
  audioWorklet = { addModule: vi.fn().mockResolvedValue(undefined) };
  destination = {};
  listeners: Record<string, (() => void)[]> = {};
  resume = vi.fn(async () => {
    this.state = "running";
  });
  close = vi.fn().mockResolvedValue(undefined);
  constructor(readonly options: { sampleRate: number }) {
    FakeContext.all.push(this);
  }
  addEventListener(type: string, listener: () => void) {
    (this.listeners[type] ??= []).push(listener);
  }
  createMediaStreamSource() {
    return { connect: vi.fn() };
  }
}

class FakeNode {
  port = { onmessage: null as unknown, postMessage: vi.fn() };
  connect = vi.fn();
}

function events(): AudioEngineEvents {
  return {
    onFrame: vi.fn(),
    onVoice: vi.fn(),
    onMicLost: vi.fn(),
    onPlaybackStart: vi.fn(),
    onPlaybackDone: vi.fn(),
    onPlaybackOverflow: vi.fn(),
  };
}

function track() {
  const listeners: Record<string, () => void> = {};
  return {
    stop: vi.fn(),
    addEventListener: (type: string, fn: () => void) => (listeners[type] = fn),
    listeners,
  };
}

function setup(getUserMedia: () => Promise<unknown>) {
  FakeContext.all = [];
  vi.stubGlobal("AudioContext", FakeContext);
  vi.stubGlobal("AudioWorkletNode", FakeNode);
  vi.stubGlobal("isSecureContext", true);
  vi.stubGlobal("navigator", { mediaDevices: { getUserMedia: vi.fn(getUserMedia) } });
}

afterEach(() => vi.unstubAllGlobals());

describe("audio engine start", () => {
  it("creates and resumes both audio contexts before it asks for the microphone", async () => {
    let contextsWhenAsked = 0;
    let runningWhenAsked = 0;
    setup(async () => {
      contextsWhenAsked = FakeContext.all.length;
      runningWhenAsked = FakeContext.all.filter((c) => c.resume.mock.calls.length > 0).length;
      return { getAudioTracks: () => [track()], getTracks: () => [] };
    });
    await createAudioEngine(events()).start();
    expect(contextsWhenAsked).toBe(2);
    expect(runningWhenAsked).toBe(2);
    expect(FakeContext.all.map((c) => c.options.sampleRate)).toEqual([16000, 24000]);
    expect(FakeContext.all.every((c) => c.state === "running")).toBe(true);
  });

  it("says the page is insecure when the browser hides the microphone entirely", async () => {
    setup(async () => ({}));
    vi.stubGlobal("navigator", {});
    vi.stubGlobal("isSecureContext", false);
    await expect(createAudioEngine(events()).start()).rejects.toMatchObject({ kind: "insecure" });
  });

  it("says no microphone when there is no media API on a secure page", async () => {
    setup(async () => ({}));
    vi.stubGlobal("navigator", {});
    await expect(createAudioEngine(events()).start()).rejects.toMatchObject({ kind: "no_mic" });
  });

  it("turns a refused or missing microphone into a named error", async () => {
    setup(() => Promise.reject(new DOMException("no", "NotAllowedError")));
    await expect(createAudioEngine(events()).start()).rejects.toMatchObject({
      kind: "permission",
    });
    setup(() => Promise.reject(new DOMException("none", "NotFoundError")));
    const error = await createAudioEngine(events())
      .start()
      .catch((e: unknown) => e);
    expect(error).toBeInstanceOf(MicError);
    expect((error as MicError).kind).toBe("no_mic");
  });

  it("reports the loss when the microphone track ends", async () => {
    const mic = track();
    setup(async () => ({ getAudioTracks: () => [mic], getTracks: () => [mic] }));
    const e = events();
    await createAudioEngine(e).start();
    mic.listeners.ended?.();
    expect(e.onMicLost).toHaveBeenCalled();
  });

  it("tries to resume a context the phone suspended, and stops watching after stop", async () => {
    const mic = track();
    setup(async () => ({ getAudioTracks: () => [mic], getTracks: () => [mic] }));
    const engine = createAudioEngine(events());
    await engine.start();
    const [capture] = FakeContext.all;
    capture!.state = "suspended";
    capture!.resume.mockClear();
    capture!.listeners.statechange?.forEach((fn) => fn());
    expect(capture!.resume).toHaveBeenCalled();
    engine.stop();
    expect(mic.stop).toHaveBeenCalled();
    capture!.resume.mockClear();
    document.dispatchEvent(new Event("visibilitychange"));
    expect(capture!.resume).not.toHaveBeenCalled();
  });
});
