import { act, renderHook } from "@testing-library/react";
import type { ReactNode } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { resetPrefsCache, setPrefs } from "../core/prefs";
import { fakes } from "../test/fakes";
import { ServicesProvider, type Services } from "../services";
import { RECONNECT_DELAYS_MS, useVoice } from "./useVoice";
import type { VoiceAction } from "./voiceState";

function setup() {
  const fake = fakes();
  const sessions: Array<{
    workOrderId: string;
    dispatch: (a: VoiceAction) => void;
    controller: Services["createVoice"] extends (...a: never[]) => infer R ? R : never;
  }> = [];
  const services: Services = {
    ...fake.services,
    createVoice: (workOrderId, dispatch) => {
      const controller = {
        start: vi.fn().mockResolvedValue(undefined),
        stop: vi.fn(),
        pttDown: vi.fn(),
        pttUp: vi.fn(),
        setMode: vi.fn(),
        tapConfirm: vi.fn(),
      };
      sessions.push({ workOrderId, dispatch, controller });
      return controller;
    },
  };
  const wrapper = ({ children }: { children: ReactNode }) => (
    <ServicesProvider value={services}>{children}</ServicesProvider>
  );
  const hook = renderHook(() => useVoice(), { wrapper });
  return { hook, sessions };
}

const send = (action: VoiceAction, session: { dispatch: (a: VoiceAction) => void }) =>
  act(() => session.dispatch(action));

beforeEach(() => vi.useFakeTimers());
afterEach(() => {
  vi.useRealTimers();
  localStorage.clear();
  resetPrefsCache();
});

describe("useVoice reconnect", () => {
  it("starts a session for the job and reports it active", () => {
    const { hook, sessions } = setup();
    act(() => hook.result.current.start("WO-4412"));
    expect(sessions).toHaveLength(1);
    expect(sessions[0]!.workOrderId).toBe("WO-4412");
    expect(sessions[0]!.controller.start).toHaveBeenCalled();
    send({ type: "open" }, sessions[0]!);
    expect(hook.result.current.active).toBe(true);
  });

  it("reconnects the same job after a drop, with the backoff, and succeeds on the third try", () => {
    const { hook, sessions } = setup();
    act(() => hook.result.current.start("WO-4412"));
    send({ type: "open" }, sessions[0]!);
    send({ type: "closed" }, sessions[0]!);
    expect(hook.result.current.state.reconnecting).toBe(true);
    expect(hook.result.current.active).toBe(true);
    expect(sessions).toHaveLength(1);

    act(() => vi.advanceTimersByTime(RECONNECT_DELAYS_MS[0] - 1));
    expect(sessions).toHaveLength(1);
    act(() => vi.advanceTimersByTime(1));
    expect(sessions).toHaveLength(2);
    expect(sessions[1]!.workOrderId).toBe("WO-4412");
    send(
      { type: "closed", error: "Could not reach the voice service.", code: "network" },
      sessions[1]!,
    );

    act(() => vi.advanceTimersByTime(RECONNECT_DELAYS_MS[1]));
    expect(sessions).toHaveLength(3);
    send({ type: "open" }, sessions[2]!);
    expect(hook.result.current.state).toMatchObject({ reconnecting: false, gaveUp: false });
    expect(hook.result.current.state.connection).toBe("open");

    // The counter starts again after a success: the next drop waits one second.
    send({ type: "closed" }, sessions[2]!);
    act(() => vi.advanceTimersByTime(RECONNECT_DELAYS_MS[0]));
    expect(sessions).toHaveLength(4);
  });

  it("gives up after the last try and offers a fresh start", () => {
    const { hook, sessions } = setup();
    act(() => hook.result.current.start("WO-4412"));
    send({ type: "open" }, sessions[0]!);
    send({ type: "closed" }, sessions[0]!);
    for (let i = 0; i < RECONNECT_DELAYS_MS.length; i++) {
      act(() => vi.advanceTimersByTime(RECONNECT_DELAYS_MS[i]!));
      expect(sessions).toHaveLength(i + 2);
      send({ type: "closed", code: "network" }, sessions[i + 1]!);
    }
    expect(hook.result.current.state).toMatchObject({ gaveUp: true, reconnecting: false });
    expect(hook.result.current.active).toBe(false);
    act(() => vi.advanceTimersByTime(120000));
    expect(sessions).toHaveLength(RECONNECT_DELAYS_MS.length + 1);

    act(() => hook.result.current.start("WO-4412"));
    expect(sessions).toHaveLength(RECONNECT_DELAYS_MS.length + 2);
  });

  it("does not reconnect after the person pressed Stop", () => {
    const { hook, sessions } = setup();
    act(() => hook.result.current.start("WO-4412"));
    send({ type: "open" }, sessions[0]!);
    act(() => hook.result.current.stop());
    expect(sessions[0]!.controller.stop).toHaveBeenCalled();
    act(() => vi.advanceTimersByTime(60000));
    expect(sessions).toHaveLength(1);
    expect(hook.result.current.active).toBe(false);
  });

  it("does not retry a refused microphone", () => {
    const { hook, sessions } = setup();
    act(() => hook.result.current.start("WO-4412"));
    send({ type: "closed", error: "refused", code: "permission" }, sessions[0]!);
    act(() => vi.advanceTimersByTime(60000));
    expect(sessions).toHaveLength(1);
    expect(hook.result.current.state.errorCode).toBe("permission");
    expect(hook.result.current.state.reconnecting).toBe(false);
  });

  it.each(["insecure", "no_mic"] as const)("does not retry when the microphone is %s", (code) => {
    const { hook, sessions } = setup();
    act(() => hook.result.current.start("WO-4412"));
    send({ type: "closed", error: "x", code }, sessions[0]!);
    act(() => vi.advanceTimersByTime(60000));
    expect(sessions).toHaveLength(1);
    expect(hook.result.current.state.errorCode).toBe(code);
  });

  it("tries again after the microphone was lost, because plugging it back in fixes it", () => {
    const { hook, sessions } = setup();
    act(() => hook.result.current.start("WO-4412"));
    send({ type: "open" }, sessions[0]!);
    send({ type: "closed", error: "x", code: "mic_lost" }, sessions[0]!);
    act(() => vi.advanceTimersByTime(RECONNECT_DELAYS_MS[0]));
    expect(sessions).toHaveLength(2);
  });

  it("waits for the page to be visible before trying again", () => {
    const { hook, sessions } = setup();
    act(() => hook.result.current.start("WO-4412"));
    send({ type: "open" }, sessions[0]!);
    const visibility = vi.spyOn(document, "visibilityState", "get").mockReturnValue("hidden");
    send({ type: "closed" }, sessions[0]!);
    act(() => vi.advanceTimersByTime(RECONNECT_DELAYS_MS[0]));
    expect(sessions).toHaveLength(1);
    visibility.mockReturnValue("visible");
    act(() => {
      document.dispatchEvent(new Event("visibilitychange"));
    });
    expect(sessions).toHaveLength(2);
  });

  it("stops the session and cancels a pending retry when the screen goes away", () => {
    const { hook, sessions } = setup();
    act(() => hook.result.current.start("WO-4412"));
    send({ type: "open" }, sessions[0]!);
    send({ type: "closed" }, sessions[0]!);
    hook.unmount();
    act(() => vi.advanceTimersByTime(60000));
    expect(sessions).toHaveLength(1);
  });

  it("puts a new session into push to talk when the noisy place switch is on", () => {
    setPrefs({ noisyPlace: true });
    const { hook, sessions } = setup();
    act(() => hook.result.current.start("WO-4412"));
    send({ type: "open" }, sessions[0]!);
    expect(sessions[0]!.controller.setMode).toHaveBeenCalledWith("ptt");
  });

  it("leaves listening mode alone when the switch is off", () => {
    const { hook, sessions } = setup();
    act(() => hook.result.current.start("WO-4412"));
    send({ type: "open" }, sessions[0]!);
    expect(sessions[0]!.controller.setMode).not.toHaveBeenCalled();
  });
});
