import { describe, expect, it, vi } from "vitest";
import { CUES, createCues, cueForChange, tickDue, type CueSnapshot } from "./cues";

function fakeAudio() {
  const oscillators: Array<{ frequency: { value: number }; start: ReturnType<typeof vi.fn> }> = [];
  const context = {
    currentTime: 0,
    destination: {},
    resume: vi.fn().mockResolvedValue(undefined),
    createOscillator: () => {
      const osc = {
        frequency: { value: 0 },
        connect: vi.fn(),
        start: vi.fn(),
        stop: vi.fn(),
      };
      oscillators.push(osc);
      return osc;
    },
    createGain: () => ({
      gain: { setValueAtTime: vi.fn(), linearRampToValueAtTime: vi.fn() },
      connect: vi.fn(),
    }),
  };
  return { context: context as unknown as AudioContext, oscillators };
}

const on = { sound: true, vibration: true };

describe("cue player", () => {
  it("vibrates with the pattern and plays one tone per note", () => {
    const vibrate = vi.fn().mockReturnValue(true);
    const audio = fakeAudio();
    createCues(() => on, { vibrate, createAudio: () => audio.context }).play("managerYes");
    expect(vibrate).toHaveBeenCalledWith(CUES.managerYes.vibrate);
    expect(audio.oscillators.map((o) => o.frequency.value)).toEqual([523, 784]);
  });

  it("plays nothing when sound and vibration are switched off", () => {
    const vibrate = vi.fn();
    const audio = fakeAudio();
    const player = createCues(() => ({ sound: false, vibration: false }), {
      vibrate,
      createAudio: () => audio.context,
    });
    player.play("saved");
    expect(vibrate).not.toHaveBeenCalled();
    expect(audio.oscillators).toHaveLength(0);
  });

  it("keeps the two switches apart", () => {
    const vibrate = vi.fn();
    const audio = fakeAudio();
    const env = { vibrate, createAudio: () => audio.context };
    createCues(() => ({ sound: true, vibration: false }), env).play("saved");
    expect(vibrate).not.toHaveBeenCalled();
    expect(audio.oscillators).toHaveLength(3);
    const quiet = fakeAudio();
    createCues(() => ({ sound: false, vibration: true }), {
      vibrate,
      createAudio: () => quiet.context,
    }).play("saved");
    expect(vibrate).toHaveBeenCalledTimes(1);
    expect(quiet.oscillators).toHaveLength(0);
  });

  it("never plays a sound over the agent's voice, but still vibrates", () => {
    const vibrate = vi.fn();
    const audio = fakeAudio();
    createCues(() => on, { vibrate, createAudio: () => audio.context }).play("managerYes", {
      speaking: true,
    });
    expect(audio.oscillators).toHaveLength(0);
    expect(vibrate).toHaveBeenCalled();
  });

  it("does not vibrate for the tick, which has no pattern", () => {
    const vibrate = vi.fn();
    createCues(() => on, { vibrate, createAudio: () => null }).play("tick");
    expect(vibrate).not.toHaveBeenCalled();
  });

  it("degrades silently with no vibrate and no audio, and when they throw", () => {
    expect(() => createCues(() => on, {}).play("problem")).not.toThrow();
    const throwing = {
      vibrate: () => {
        throw new Error("no");
      },
      createAudio: () => {
        throw new Error("no");
      },
    };
    expect(() => createCues(() => on, throwing).play("problem")).not.toThrow();
  });

  it("creates the audio context once", () => {
    const audio = fakeAudio();
    const createAudio = vi.fn(() => audio.context);
    const player = createCues(() => on, { createAudio });
    player.play("listening");
    player.play("listening");
    expect(createAudio).toHaveBeenCalledTimes(1);
  });
});

const snap = (over: Partial<CueSnapshot> = {}): CueSnapshot => ({
  phase: "DRAFTING",
  confirmationState: null,
  lastDecision: null,
  voiceOpen: false,
  problem: false,
  ...over,
});

describe("cueForChange", () => {
  it("does not cue the first snapshot", () => {
    expect(cueForChange(null, snap({ phase: "COMMITTED", voiceOpen: true }))).toBeNull();
  });

  it("cues the manager's yes and no, and nothing for no change", () => {
    const waiting = snap({ phase: "AWAITING_APPROVAL" });
    expect(cueForChange(waiting, snap({ phase: "READING_BACK" }))).toBe("managerYes");
    expect(cueForChange(waiting, snap({ phase: "APPROVED" }))).toBe("managerYes");
    expect(cueForChange(waiting, snap({ phase: "DRAFTING", lastDecision: "rejected" }))).toBe(
      "managerNo",
    );
    expect(cueForChange(waiting, waiting)).toBeNull();
    // A correction by the technician sends the draft back to drafting: not a manager no.
    expect(cueForChange(waiting, snap({ phase: "DRAFTING", lastDecision: null }))).toBeNull();
  });

  it("cues the moment the window arms, once", () => {
    const opened = snap({ phase: "READING_BACK", confirmationState: "opened" });
    const armed = snap({ phase: "AWAITING_CONFIRMATION", confirmationState: "armed" });
    expect(cueForChange(opened, armed)).toBe("confirmNow");
    expect(cueForChange(armed, armed)).toBeNull();
  });

  it("cues saved, listening and problems", () => {
    expect(
      cueForChange(snap({ phase: "AWAITING_CONFIRMATION" }), snap({ phase: "COMMITTED" })),
    ).toBe("saved");
    expect(cueForChange(snap(), snap({ voiceOpen: true }))).toBe("listening");
    expect(cueForChange(snap(), snap({ problem: true }))).toBe("problem");
    expect(cueForChange(snap({ problem: true }), snap({ problem: true }))).toBeNull();
  });
});

describe("tickDue", () => {
  it("ticks only in the last five seconds of an armed window", () => {
    expect(tickDue(true, 5)).toBe(true);
    expect(tickDue(true, 1)).toBe(true);
    expect(tickDue(true, 6)).toBe(false);
    expect(tickDue(true, 0)).toBe(false);
    expect(tickDue(false, 3)).toBe(false);
  });
});
