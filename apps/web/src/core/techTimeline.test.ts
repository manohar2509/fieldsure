import { describe, expect, it } from "vitest";
import type { AgentAction, WorkOrderTurn } from "./api";
import { buildTimeline, clockOf, eventKey, GAP_MS, isToday, latestEvent } from "./techTimeline";

const at = (minutes: number) => new Date(Date.UTC(2026, 11, 5, 5, minutes)).toISOString();
const turn = (id: string, speaker: "user" | "model", minutes: number): WorkOrderTurn => ({
  id,
  speaker,
  text: `${speaker} ${id}`,
  created_at: at(minutes),
});
const action = (
  seq: number,
  kind: AgentAction["kind"],
  summary: string,
  minutes: number,
  outcome: AgentAction["outcome"] = "info",
): AgentAction => ({
  seq,
  at: at(minutes),
  kind,
  outcome,
  summary,
  code: null,
  reason: null,
  version: 1,
});

describe("eventKey", () => {
  it("knows the four steps by the sentences the server writes", () => {
    expect(
      eventKey(action(1, "human", "Asked the manager to approve version 2 because x", 0)),
    ).toBe("sent");
    expect(eventKey(action(2, "human", "The manager approved version 2", 0))).toBe("yes");
    expect(eventKey(action(3, "human", "The manager said no to version 2", 0))).toBe("no");
    expect(
      eventKey(
        action(
          4,
          "commit",
          "Saved. The repair is authorised and the parts are reserved",
          0,
          "allowed",
        ),
      ),
    ).toBe("saved");
  });

  it("ignores everything else, including a refused commit", () => {
    expect(eventKey(action(5, "heard", "Heard: valve", 0))).toBeNull();
    expect(eventKey(action(6, "tool_call", "Asked the manager", 0))).toBeNull();
    expect(eventKey(action(7, "human", "Something else", 0))).toBeNull();
    expect(eventKey(action(8, "commit", "Not saved", 0, "refused"))).toBeNull();
  });
});

describe("clockOf", () => {
  it("is 24 hour with Latin digits, and empty for nonsense", () => {
    expect(clockOf(new Date(2026, 11, 5, 9, 5))).toBe("09:05");
    expect(clockOf(new Date(2026, 11, 5, 23, 40))).toBe("23:40");
    expect(clockOf("not a time")).toBe("");
  });

  it("tells today from another day", () => {
    const now = new Date(2026, 11, 5, 12).getTime();
    expect(isToday(new Date(2026, 11, 5, 1).getTime(), now)).toBe(true);
    expect(isToday(new Date(2026, 11, 4, 23).getTime(), now)).toBe(false);
  });
});

describe("buildTimeline", () => {
  it("puts messages and steps in time order, oldest first", () => {
    const items = buildTimeline(
      [turn("b", "model", 1), turn("a", "user", 0)],
      [action(1, "human", "Asked the manager to approve version 1", 1)],
    );
    expect(items.map((item) => item.id)).toEqual(["m:a", "m:b", "e:1"]);
  });

  it("marks a pause of more than two minutes, and not a shorter one", () => {
    const items = buildTimeline(
      [turn("a", "user", 0), turn("b", "model", 1), turn("c", "user", 5)],
      [],
    );
    expect(items.filter((item) => item.kind === "gap")).toHaveLength(1);
    expect(items[2]).toMatchObject({ kind: "gap" });
    expect(GAP_MS).toBe(120000);
  });

  it("keeps the last 20 messages and only the steps inside their span", () => {
    const turns = Array.from({ length: 25 }, (_, i) => turn(`t${i}`, i % 2 ? "model" : "user", i));
    const items = buildTimeline(turns, [
      action(1, "human", "Asked the manager to approve version 1", 2),
      action(2, "human", "The manager approved version 1", 10),
    ]);
    const messages = items.filter((item) => item.kind === "message");
    expect(messages).toHaveLength(20);
    expect(messages[0]).toMatchObject({ id: "m:t5" });
    expect(items.filter((item) => item.kind === "event").map((item) => item.id)).toEqual(["e:2"]);
  });

  it("is empty with no messages, and drops a turn with a bad time", () => {
    expect(buildTimeline([], [])).toEqual([]);
    expect(buildTimeline([{ ...turn("a", "user", 0), created_at: "nope" }], [])).toEqual([]);
  });
});

describe("latestEvent", () => {
  it("gives the newest time of a step, or null", () => {
    const list = [
      action(1, "human", "Asked the manager to approve version 1", 1),
      action(2, "human", "Asked the manager to approve version 2", 7),
    ];
    expect(latestEvent(list, "sent")).toBe(Date.parse(at(7)));
    expect(latestEvent(list, "saved")).toBeNull();
  });
});
