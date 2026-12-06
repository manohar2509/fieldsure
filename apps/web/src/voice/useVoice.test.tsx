import { act, renderHook } from "@testing-library/react";
import type { ReactNode } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { resetPrefsCache, setPrefs } from "../core/prefs";
import { fakes } from "../test/fakes";
import { ServicesProvider, type Services } from "../services";
import { RECONNECT_DELAYS_MS, RECONNECT_STABLE_MS, useVoice } from "./useVoice";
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

    // Reset only after the ready connection remains stable.
    act(() => vi.advanceTimersByTime(RECONNECT_STABLE_MS));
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

  it("bounds retries even when every connection briefly becomes ready", () => {
    const { hook, sessions } = setup();
    act(() => hook.result.current.start("WO-4412"));
    for (let i = 0; i <= RECONNECT_DELAYS_MS.length; i++) {
      send({ type: "open" }, sessions[i]!);
      send({ type: "closed", code: "network" }, sessions[i]!);
      if (i < RECONNECT_DELAYS_MS.length)
        act(() => vi.advanceTimersByTime(RECONNECT_DELAYS_MS[i]!));
    }
    expect(hook.result.current.state.gaveUp).toBe(true);
    act(() => vi.advanceTimersByTime(120000));
    expect(sessions).toHaveLength(RECONNECT_DELAYS_MS.length + 1);
  });

  it("does not retry a server refusal", () => {
    const { hook, sessions } = setup();
    act(() => hook.result.current.start("WO-4412"));
    send({ type: "closed", code: "server" }, sessions[0]!);
    act(() => vi.advanceTimersByTime(120000));
    expect(sessions).toHaveLength(1);
    expect(hook.result.current.state.reconnecting).toBe(false);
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

  it("removes a hidden-page retry when the person stops and starts another job", () => {
    const { hook, sessions } = setup();
    act(() => hook.result.current.start("WO-4412"));
    send({ type: "open" }, sessions[0]!);
    const visibility = vi.spyOn(document, "visibilityState", "get").mockReturnValue("hidden");
    send({ type: "closed" }, sessions[0]!);
    act(() => vi.advanceTimersByTime(RECONNECT_DELAYS_MS[0]));
    act(() => hook.result.current.stop());
    act(() => hook.result.current.start("WO-NEW"));
    visibility.mockReturnValue("visible");
    act(() => document.dispatchEvent(new Event("visibilitychange")));
    expect(sessions).toHaveLength(2);
    expect(sessions[1]!.workOrderId).toBe("WO-NEW");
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

  it("uses the explicit push to talk preference", () => {
    setPrefs({ micMode: "ptt" });
    const { hook, sessions } = setup();
    act(() => hook.result.current.start("WO-4412"));
    send({ type: "open" }, sessions[0]!);
    expect(sessions[0]!.controller.setMode).toHaveBeenCalledWith("ptt");
  });

  it("leaves listening mode alone when the switch is off", () => {
    const { hook, sessions } = setup();
    act(() => hook.result.current.start("WO-4412"));
    send({ type: "open" }, sessions[0]!);
    expect(sessions[0]!.controller.setMode).toHaveBeenCalledWith("listening");
  });
});

describe("language renewal and spoken session control", () => {
  it("stops before saving and renews only the active job", async () => {
    const { hook, sessions } = setup();
    act(() => hook.result.current.start("WO-4412"));
    send({ type: "open" }, sessions[0]!);
    const save = vi.fn(async () => expect(sessions[0]!.controller.stop).toHaveBeenCalled());
    await act(async () => hook.result.current.refreshAfter(save));
    expect(save).toHaveBeenCalledOnce();
    expect(sessions).toHaveLength(2);
    expect(sessions[1]!.workOrderId).toBe("WO-4412");
  });

  it("does not start a session that was stopped", async () => {
    const { hook, sessions } = setup();
    await act(async () => hook.result.current.refreshAfter(async () => undefined));
    expect(sessions).toHaveLength(0);
  });

  it("honors an explicit stop during a pending language save", async () => {
    const { hook, sessions } = setup();
    act(() => hook.result.current.start("WO-4412"));
    let done!: () => void;
    let pending!: Promise<void>;
    act(() => {
      pending = hook.result.current.refreshAfter(
        () =>
          new Promise<void>((resolve) => {
            done = resolve;
          }),
      );
    });
    act(() => hook.result.current.stop());
    await act(async () => {
      done();
      await pending;
    });
    expect(sessions).toHaveLength(1);
  });

  it("does not restart after the screen unmounts during save", async () => {
    const { hook, sessions } = setup();
    act(() => hook.result.current.start("WO-4412"));
    let done!: () => void;
    let pending!: Promise<void>;
    act(() => {
      pending = hook.result.current.refreshAfter(
        () =>
          new Promise<void>((resolve) => {
            done = resolve;
          }),
      );
    });
    hook.unmount();
    await act(async () => {
      done();
      await pending;
    });
    expect(sessions).toHaveLength(1);
  });

  it("keeps the microphone stopped after a failed save", async () => {
    const { hook, sessions } = setup();
    act(() => hook.result.current.start("WO-4412"));
    await act(async () => {
      await expect(
        hook.result.current.refreshAfter(async () => {
          throw new Error("network");
        }),
      ).rejects.toThrow("network");
    });
    expect(sessions).toHaveLength(1);
    expect(sessions[0]!.controller.stop).toHaveBeenCalled();
  });

  it.each(["pause", "end"] as const)("stops capture and reconnect for spoken %s", (action) => {
    const { hook, sessions } = setup();
    act(() => hook.result.current.start("WO-4412"));
    send({ type: "open" }, sessions[0]!);
    send({ type: "server", message: { type: "session_control", action } }, sessions[0]!);
    expect(sessions[0]!.controller.stop).toHaveBeenCalled();
    expect(hook.result.current.active).toBe(false);
    expect(hook.result.current.state.sessionControl).toBe(action);
    send({ type: "closed" }, sessions[0]!);
    act(() => vi.advanceTimersByTime(60000));
    expect(sessions).toHaveLength(1);
    act(() => hook.result.current.start("WO-4412"));
    expect(sessions).toHaveLength(2);
  });

  it("does not force push to talk from a legacy noise preference", () => {
    setPrefs({ noisyPlace: true });
    const { hook, sessions } = setup();
    act(() => hook.result.current.start("WO-4412"));
    send({ type: "open" }, sessions[0]!);
    expect(sessions[0]!.controller.setMode).toHaveBeenCalledWith("listening");
  });
});
