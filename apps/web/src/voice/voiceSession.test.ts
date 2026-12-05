import { describe, expect, it, vi } from "vitest";
import type { AudioEngine, AudioEngineEvents } from "./audioEngine";
import { micLevel } from "./micLevel";
import { int16ToBytes } from "./pcm";
import { encodeMessage, type ClientMessage } from "./protocol";
import { VoiceSession } from "./voiceSession";
import type { VoiceAction } from "./voiceState";

class FakeSocket {
  static OPEN = 1;
  readyState = 1;
  binaryType = "";
  sent: (string | ArrayBuffer)[] = [];
  onopen: (() => void) | null = null;
  onerror: (() => void) | null = null;
  onclose: (() => void) | null = null;
  onmessage: ((event: MessageEvent) => void) | null = null;
  send(data: string | ArrayBuffer) {
    this.sent.push(data);
  }
  close = vi.fn();
  receive(data: string | ArrayBuffer) {
    this.onmessage?.({ data } as MessageEvent);
  }
  get json(): ClientMessage[] {
    return this.sent.filter((d): d is string => typeof d === "string").map((d) => JSON.parse(d));
  }
  get audio() {
    return this.sent.filter((d) => typeof d !== "string");
  }
}

async function setup(acknowledgeHello = true) {
  vi.stubGlobal("WebSocket", FakeSocket);
  const socket = new FakeSocket();
  const engine = {
    start: vi.fn().mockResolvedValue(undefined),
    stop: vi.fn(),
    play: vi.fn(),
    flush: vi.fn(),
    beginPlayback: vi.fn(),
  };
  let events!: AudioEngineEvents;
  const actions: VoiceAction[] = [];
  const session = new VoiceSession({
    token: "tok",
    workOrderId: "WO-4412",
    createSocket: () => socket as unknown as WebSocket,
    createEngine: (e) => {
      events = e;
      return engine as AudioEngine;
    },
    dispatch: (a) => actions.push(a),
  });
  const started = session.start();
  await vi.waitFor(() => expect(socket.onopen).toBeTruthy());
  socket.onopen?.();
  await started;
  if (acknowledgeHello) {
    socket.receive(JSON.stringify({ type: "mode", mode: "listening" }));
    socket.receive(JSON.stringify({ type: "ready" }));
  }
  return { session, socket, engine, events, actions };
}

const frame = Int16Array.from([1, 2, 3]);

describe("VoiceSession", () => {
  it("bounds startup without readiness and ignores late ready and captured audio", async () => {
    vi.useFakeTimers();
    try {
      const { session, socket, events, actions, engine } = await setup(false);
      expect(actions.some((action) => action.type === "open")).toBe(false);
      await vi.advanceTimersByTimeAsync(30000);
      expect(actions.at(-1)).toMatchObject({ type: "closed", code: "network" });
      expect(engine.stop).toHaveBeenCalled();
      socket.receive(JSON.stringify({ type: "ready" }));
      events.onFrame(frame);
      expect(socket.audio).toHaveLength(0);
      expect(actions.some((action) => action.type === "open")).toBe(false);
      session.stop();
    } finally {
      vi.useRealTimers();
    }
  });

  it("keeps hello first when the mode changes during connection", async () => {
    vi.stubGlobal("WebSocket", FakeSocket);
    const socket = new FakeSocket();
    const actions: VoiceAction[] = [];
    const engine = {
      start: vi.fn().mockResolvedValue(undefined),
      stop: vi.fn(),
      play: vi.fn(),
      flush: vi.fn(),
      beginPlayback: vi.fn(),
    };
    const session = new VoiceSession({
      token: "tok",
      workOrderId: "WO",
      createSocket: () => socket as unknown as WebSocket,
      createEngine: () => engine,
      dispatch: (action) => actions.push(action),
    });
    const started = session.start();
    await vi.waitFor(() => expect(socket.onopen).toBeTruthy());
    session.setMode("ptt");
    expect(socket.json).toEqual([]);
    socket.onopen?.();
    await started;
    expect(socket.json).toEqual([
      { type: "hello", token: "tok", work_order_id: "WO", mode: "ptt" },
    ]);
    expect(actions.at(-1)).toEqual({ type: "mode", mode: "ptt" });
    expect(actions.some((action) => action.type === "open")).toBe(false);
  });

  it.each(["stop", "close", "error"] as const)(
    "settles pending startup on %s without duplicate or late events",
    async (outcome) => {
      vi.stubGlobal("WebSocket", FakeSocket);
      const socket = new FakeSocket();
      socket.readyState = 0;
      const actions: VoiceAction[] = [];
      const engine = {
        start: vi.fn().mockResolvedValue(undefined),
        stop: vi.fn(),
        play: vi.fn(),
        flush: vi.fn(),
        beginPlayback: vi.fn(),
      };
      const session = new VoiceSession({
        token: "t",
        workOrderId: "WO",
        createSocket: () => socket as unknown as WebSocket,
        createEngine: () => engine,
        dispatch: (action) => actions.push(action),
      });
      const started = session.start();
      await vi.waitFor(() => expect(socket.onopen).toBeTruthy());
      const lateMessage = socket.onmessage!;
      if (outcome === "stop") session.stop();
      else if (outcome === "close") socket.onclose?.();
      else socket.onerror?.();
      await started;
      expect(engine.stop).toHaveBeenCalledTimes(1);
      expect(actions.filter((action) => action.type === "closed")).toHaveLength(
        outcome === "stop" ? 0 : 1,
      );
      expect(actions.some((action) => action.type === "open")).toBe(false);
      const count = actions.length;
      lateMessage({ data: JSON.stringify({ type: "mode", mode: "ptt" }) } as MessageEvent);
      expect(actions).toHaveLength(count);
      expect(socket.onmessage).toBeNull();
      expect(socket.onclose).toBeNull();
    },
  );

  it("releases the microphone when the server closes the socket", async () => {
    const { socket, engine, actions } = await setup();
    socket.onclose?.();
    expect(engine.stop).toHaveBeenCalled();
    expect(actions.at(-1)).toEqual({ type: "closed" });
  });

  it("releases audio that finishes starting after the user stopped, and never opens a socket", async () => {
    vi.stubGlobal("WebSocket", FakeSocket);
    let ready!: () => void;
    const engine = {
      start: vi.fn(
        () =>
          new Promise<void>((resolve) => {
            ready = resolve;
          }),
      ),
      stop: vi.fn(),
      play: vi.fn(),
      flush: vi.fn(),
      beginPlayback: vi.fn(),
    };
    const createSocket = vi.fn();
    const actions: VoiceAction[] = [];
    const session = new VoiceSession({
      token: "t",
      workOrderId: "WO",
      createSocket,
      createEngine: () => engine,
      dispatch: (a) => actions.push(a),
    });
    const starting = session.start();
    session.stop();
    ready();
    await starting;
    expect(engine.stop).toHaveBeenCalled();
    expect(createSocket).not.toHaveBeenCalled();
    expect(actions.some((a) => a.type === "open")).toBe(false);
  });

  it("opens the socket only after the microphone is ready, so a slow permission prompt cannot time the hello out", async () => {
    vi.stubGlobal("WebSocket", FakeSocket);
    let ready!: () => void;
    const engine = {
      start: vi.fn(
        () =>
          new Promise<void>((resolve) => {
            ready = resolve;
          }),
      ),
      stop: vi.fn(),
      play: vi.fn(),
      flush: vi.fn(),
      beginPlayback: vi.fn(),
    };
    const socket = new FakeSocket();
    const createSocket = vi.fn(() => socket as unknown as WebSocket);
    const session = new VoiceSession({
      token: "t",
      workOrderId: "WO",
      createSocket,
      createEngine: () => engine,
      dispatch: vi.fn(),
    });
    const starting = session.start();
    await Promise.resolve();
    expect(createSocket).not.toHaveBeenCalled();
    ready();
    await vi.waitFor(() => expect(createSocket).toHaveBeenCalled());
    socket.onopen?.();
    await starting;
    expect(socket.json[0]).toMatchObject({ type: "hello" });
  });

  it("sends no audio before hello: the server closes a socket whose first message is not hello", async () => {
    vi.stubGlobal("WebSocket", FakeSocket);
    const socket = new FakeSocket();
    let events!: AudioEngineEvents;
    const engine = {
      start: vi.fn().mockResolvedValue(undefined),
      stop: vi.fn(),
      play: vi.fn(),
      flush: vi.fn(),
      beginPlayback: vi.fn(),
    };
    const session = new VoiceSession({
      token: "t",
      workOrderId: "WO",
      createSocket: () => socket as unknown as WebSocket,
      createEngine: (e) => {
        events = e;
        return engine;
      },
      dispatch: vi.fn(),
    });
    const starting = session.start();
    await vi.waitFor(() => expect(socket.onopen).toBeTruthy());
    events.onFrame(frame);
    expect(socket.sent).toHaveLength(0);
    socket.onopen?.();
    await starting;
    events.onFrame(frame);
    expect(socket.sent.map((d) => typeof d)).toEqual(["string"]);
    socket.receive(JSON.stringify({ type: "ready" }));
    events.onFrame(frame);
    expect(socket.sent.map((d) => typeof d)).toEqual(["string", "object"]);
  });

  it("sends the token in the first message, not in a URL, then starts the audio", async () => {
    const { socket, engine, actions } = await setup();
    expect(socket.json[0]).toEqual({
      type: "hello",
      token: "tok",
      work_order_id: "WO-4412",
      mode: "listening",
    });
    expect(engine.start).toHaveBeenCalled();
    expect(actions).toContainEqual({ type: "open" });
  });

  it("sends microphone frames as binary while listening", async () => {
    const { socket, events } = await setup();
    events.onFrame(frame);
    expect(socket.audio).toEqual([int16ToBytes(frame)]);
  });

  it("sends audio in push-to-talk only while the button is held", async () => {
    const { session, socket, events } = await setup();
    session.setMode("ptt");
    socket.receive(JSON.stringify({ type: "mode", mode: "ptt" }));
    events.onFrame(frame);
    expect(socket.audio).toHaveLength(0);
    session.pttDown();
    events.onFrame(frame);
    session.pttUp();
    events.onFrame(frame);
    expect(socket.audio).toHaveLength(1);
    expect(socket.json.map((m) => m.type)).toEqual(["hello", "set_mode", "ptt_start", "ptt_stop"]);
  });

  it("keeps effective listening mode until the server acknowledges push-to-talk", async () => {
    const { session, socket, events, actions } = await setup();
    session.setMode("ptt");
    events.onFrame(frame);
    expect(socket.audio).toHaveLength(0);
    expect(actions.filter((action) => action.type === "mode").at(-1)).toEqual({
      type: "mode",
      mode: "listening",
    });
    socket.receive(JSON.stringify({ type: "mode", mode: "ptt" }));
    events.onFrame(frame);
    expect(socket.audio).toHaveLength(0);
    expect(actions.at(-1)).toEqual({ type: "server", message: { type: "mode", mode: "ptt" } });
  });

  it("does not interrupt playback from microphone activity while switching modes", async () => {
    const { session, socket, engine, events } = await setup();
    events.onPlaybackStart();
    session.setMode("ptt");
    events.onVoice("start");
    expect(engine.flush).not.toHaveBeenCalled();
    expect(socket.json.some((message) => message.type === "interrupt")).toBe(false);
  });

  it("queues mode choices until the initial hello acknowledgment to avoid confusing it with renewal", async () => {
    const { session, socket, events } = await setup(false);
    session.setMode("ptt");
    session.setMode("listening");
    events.onFrame(frame);
    expect(socket.audio).toHaveLength(0);
    expect(socket.json.map((message) => message.type)).toEqual(["hello"]);
    socket.receive(JSON.stringify({ type: "mode", mode: "listening" }));
    events.onFrame(frame);
    expect(socket.audio).toHaveLength(0);
    socket.receive(JSON.stringify({ type: "ready" }));
    events.onFrame(frame);
    expect(socket.audio).toHaveLength(1);
    expect(socket.json.map((message) => message.type)).toEqual(["hello"]);
  });

  it("keeps capture paused through old acknowledgments until the latest mode is acknowledged", async () => {
    const { session, socket, events, actions } = await setup();
    session.setMode("ptt");
    socket.receive(JSON.stringify({ type: "mode", mode: "listening" }));
    events.onFrame(frame);
    expect(socket.audio).toHaveLength(0);
    expect(actions).toContainEqual({ type: "mode_pending", pending: true });
    session.setMode("listening");
    socket.receive(JSON.stringify({ type: "mode", mode: "ptt" }));
    session.pttDown();
    events.onFrame(frame);
    expect(socket.audio).toHaveLength(0);
    expect(socket.json.map((message) => message.type)).toEqual(["hello", "set_mode", "set_mode"]);
    socket.receive(JSON.stringify({ type: "mode", mode: "listening" }));
    events.onFrame(frame);
    expect(socket.audio).toHaveLength(1);
    expect(actions).toContainEqual({ type: "mode_pending", pending: false });
  });

  it("ends a held PTT burst before switching to listening", async () => {
    const { session, socket, events, actions } = await setup();
    session.setMode("ptt");
    socket.receive(JSON.stringify({ type: "mode", mode: "ptt" }));
    session.pttDown();
    session.setMode("listening");
    expect(socket.json.slice(-2)).toEqual([
      { type: "ptt_stop" },
      { type: "set_mode", mode: "listening" },
    ]);
    expect(actions).toContainEqual({ type: "ptt", held: false });
    session.pttUp();
    expect(socket.json.filter((message) => message.type === "ptt_stop")).toHaveLength(1);
    events.onFrame(frame);
    expect(socket.audio).toHaveLength(0);
    socket.receive(JSON.stringify({ type: "mode", mode: "listening" }));
    events.onFrame(frame);
    expect(socket.audio).toHaveLength(1);
  });

  it("keeps a held burst active when the same mode is selected again", async () => {
    const { session, socket, events, actions } = await setup();
    session.setMode("ptt");
    socket.receive(JSON.stringify({ type: "mode", mode: "ptt" }));
    session.pttDown();
    const before = actions.length;
    session.setMode("ptt");
    expect(actions).toHaveLength(before);
    expect(socket.json.at(-1)).toEqual({ type: "ptt_start" });
    events.onFrame(frame);
    expect(socket.audio).toHaveLength(1);
    session.pttUp();
    expect(socket.json.at(-1)).toEqual({ type: "ptt_stop" });
  });

  it("flushes playback first and then tells the server when the technician speaks over the reply", async () => {
    const { socket, engine, events, actions } = await setup();
    events.onPlaybackStart();
    events.onVoice("start");
    expect(engine.flush).toHaveBeenCalledTimes(1);
    expect(socket.json.at(-1)).toEqual({ type: "interrupt" });
    expect(actions).toContainEqual({ type: "barge_in" });
  });

  it("does not interrupt when nothing is playing", async () => {
    const { socket, engine, events } = await setup();
    events.onVoice("start");
    expect(engine.flush).not.toHaveBeenCalled();
    expect(socket.json.map((m) => m.type)).toEqual(["hello", "speech_start"]);
  });

  it("plays binary audio from the server and drops queued audio on a flush message", async () => {
    const { socket, engine } = await setup();
    socket.receive(int16ToBytes(frame));
    expect(engine.play).toHaveBeenCalledWith(frame);
    socket.receive(encodeMessage({ type: "flush" }));
    expect(engine.flush).toHaveBeenCalled();
  });

  it("reports the end of playback to the server", async () => {
    const { socket, events } = await setup();
    events.onPlaybackStart();
    events.onPlaybackDone();
    expect(socket.json.at(-1)).toEqual({ type: "playback_done", id: null });
  });

  it("binds completion to the worklet generation and ignores delayed older completion", async () => {
    const { socket, engine, events } = await setup();
    socket.receive(encodeMessage({ type: "playback", id: "old-window" }));
    socket.receive(encodeMessage({ type: "playback", id: "new-window" }));
    expect(engine.beginPlayback).toHaveBeenLastCalledWith("new-window");
    events.onPlaybackDone("old-window");
    expect(socket.json.filter((message) => message.type === "playback_done")).toHaveLength(0);
    events.onPlaybackDone("new-window");
    expect(socket.json.at(-1)).toEqual({ type: "playback_done", id: "new-window" });
  });

  it("fails closed on overflow and ignores remaining audio and completion until a fresh marker", async () => {
    const { socket, engine, events } = await setup();
    socket.receive(encodeMessage({ type: "playback", id: "window" }));
    events.onPlaybackOverflow("window");
    expect(socket.json.at(-1)).toEqual({
      type: "playback_failed",
      id: "window",
      reason: "overflow",
    });
    socket.receive(int16ToBytes(frame));
    expect(engine.play).not.toHaveBeenCalled();
    events.onPlaybackDone("window");
    expect(socket.json.filter((message) => message.type === "playback_done")).toHaveLength(0);
    socket.receive(encodeMessage({ type: "playback", id: "retry" }));
    socket.receive(int16ToBytes(frame));
    expect(engine.play).toHaveBeenCalledOnce();
  });

  it("sends the tap confirmation bound to version and hash", async () => {
    const { session, socket } = await setup();
    session.tapConfirm("D-1", 4, "abcd");
    expect(socket.json.at(-1)).toEqual({
      type: "tap_confirm",
      draft_id: "D-1",
      version: 4,
      hash: "abcd",
    });
  });

  it("reports a refused microphone and stops", async () => {
    vi.stubGlobal("WebSocket", FakeSocket);
    const socket = new FakeSocket();
    const actions: VoiceAction[] = [];
    const engine = {
      start: vi.fn().mockRejectedValue(new DOMException("denied", "NotAllowedError")),
      stop: vi.fn(),
      play: vi.fn(),
      flush: vi.fn(),
      beginPlayback: vi.fn(),
    };
    const session = new VoiceSession({
      token: "t",
      workOrderId: "WO-1",
      createSocket: () => socket as unknown as WebSocket,
      createEngine: () => engine,
      dispatch: (a) => actions.push(a),
    });
    await session.start();
    expect(actions.at(-1)).toMatchObject({
      type: "closed",
      error: expect.stringContaining("Microphone permission"),
      code: "permission",
    });
    expect(engine.stop).toHaveBeenCalled();
  });

  it("names each microphone problem so the screen can say what to do", async () => {
    for (const [name, code] of [
      ["NotFoundError", "no_mic"],
      ["NotReadableError", "no_mic"],
      ["SecurityError", "permission"],
    ] as const) {
      const actions: VoiceAction[] = [];
      const session = new VoiceSession({
        token: "t",
        workOrderId: "WO-1",
        createSocket: vi.fn(),
        createEngine: () => ({
          start: vi.fn().mockRejectedValue(new DOMException("x", name)),
          stop: vi.fn(),
          play: vi.fn(),
          flush: vi.fn(),
          beginPlayback: vi.fn(),
        }),
        dispatch: (a) => actions.push(a),
      });
      await session.start();
      expect(actions.at(-1)).toMatchObject({ type: "closed", code });
    }
  });

  it("stops and says the microphone was lost when its track ends", async () => {
    const { socket, engine, events, actions } = await setup();
    events.onMicLost();
    expect(engine.stop).toHaveBeenCalled();
    expect(socket.close).toHaveBeenCalled();
    expect(actions.at(-1)).toMatchObject({ type: "closed", code: "mic_lost" });
  });

  it("feeds the level meter from captured audio but not while push-to-talk is idle", async () => {
    const { session, events } = await setup();
    const loud = Int16Array.from({ length: 320 }, (_, i) => (i % 2 ? 12000 : -12000));
    events.onFrame(loud);
    expect(micLevel.get()).toBeGreaterThan(5);
    session.setMode("ptt");
    for (let i = 0; i < 40; i++) events.onFrame(loud);
    expect(micLevel.get()).toBe(0);
  });
});

it("releases the microphone and playback on server pause", async () => {
  const { socket, engine, actions } = await setup();
  socket.receive('{"type":"session_control","action":"pause"}');
  expect(engine.stop).toHaveBeenCalled();
  expect(socket.close).toHaveBeenCalled();
  expect(actions).toContainEqual({
    type: "server",
    message: { type: "session_control", action: "pause" },
  });
});
