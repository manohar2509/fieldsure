import { describe, expect, it } from "vitest";
import { formatWindow, fromLocalInput, slaState, telHref, toLocalInput } from "./jobInfo";

const NOW = Date.parse("2026-12-06T10:00:00Z");

describe("slaState", () => {
  it("is late once the due time has passed", () => {
    expect(slaState("2026-12-06T09:59:00Z", NOW)).toBe("late");
    expect(slaState("2026-12-06T10:00:00Z", NOW)).toBe("late");
  });
  it("is soon inside the last hour and ok before that", () => {
    expect(slaState("2026-12-06T10:30:00Z", NOW)).toBe("soon");
    expect(slaState("2026-12-06T12:00:00Z", NOW)).toBe("ok");
  });
  it("says nothing without a usable time", () => {
    expect(slaState(null, NOW)).toBeNull();
    expect(slaState("not a date", NOW)).toBeNull();
  });
});

describe("formatWindow", () => {
  it("shows one day once and both ends in full across days", () => {
    const same = formatWindow("2026-12-08T04:00:00Z", "2026-12-08T08:00:00Z");
    expect(same).toContain("–");
    expect(same?.match(/Dec/g)?.length).toBe(1);
    const across = formatWindow("2026-12-08T04:00:00Z", "2026-12-10T08:00:00Z");
    expect(across?.match(/Dec/g)?.length).toBe(2);
  });
  it("returns null without a window", () => {
    expect(formatWindow(null, null)).toBeNull();
  });
});

describe("telHref and the local input", () => {
  it("keeps digits and the plus only", () => {
    expect(telHref("+91 555-010 4412")).toBe("tel:+915550104412");
  });
  it("round-trips a time through the datetime-local input", () => {
    const iso = "2026-12-08T04:00:00.000Z";
    expect(fromLocalInput(toLocalInput(iso))).toBe(iso);
    expect(fromLocalInput("")).toBeNull();
    expect(toLocalInput(null)).toBe("");
  });
});
