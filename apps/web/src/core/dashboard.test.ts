import { describe, expect, it } from "vitest";
import { ageBand, ageLabel, clockTime, NOT_AVAILABLE, secondsSince, stateLabel } from "./dashboard";

describe("ageLabel", () => {
  it("reads minutes, hours and days", () => {
    expect(ageLabel(20)).toBe("under 1 min");
    expect(ageLabel(840)).toBe("14 min");
    expect(ageLabel(3900)).toBe("1 h 5 min");
    expect(ageLabel(7200)).toBe("2 h");
    expect(ageLabel(86415)).toBe("1 day");
    expect(ageLabel(3 * 86400)).toBe("3 days");
  });
  it("never turns a missing figure into zero", () => {
    expect(ageLabel(null)).toBe(NOT_AVAILABLE);
    expect(ageLabel(undefined)).toBe(NOT_AVAILABLE);
    expect(ageLabel(-5)).toBe(NOT_AVAILABLE);
  });
});

describe("ageBand", () => {
  it("uses the server's bands: under 5, 5 to 15, over 15 minutes", () => {
    expect(ageBand(299)).toBe("fresh");
    expect(ageBand(300)).toBe("waiting");
    expect(ageBand(900)).toBe("waiting");
    expect(ageBand(901)).toBe("late");
  });
});

describe("helpers", () => {
  it("counts seconds since a timestamp and ignores a bad one", () => {
    expect(secondsSince("2026-12-05T10:00:00Z", Date.parse("2026-12-05T10:01:30Z"))).toBe(90);
    expect(secondsSince("nonsense", 1000)).toBe(0);
  });
  it("shows a missing time as not available", () => {
    expect(clockTime(null)).toBe(NOT_AVAILABLE);
    expect(clockTime("x")).toBe(NOT_AVAILABLE);
  });
  it("names technician states in words", () => {
    expect(stateLabel("on_call").text).toBe("On a call");
    expect(stateLabel("waiting_on_manager").tone).toBe("warn");
    expect(stateLabel("idle").text).toBe("Idle");
  });
});
