import { describe, expect, it, vi } from "vitest";
import { parseEvent, SseParser, streamEvents, type CoreEvent } from "./sse";

describe("SseParser", () => {
  it("reads named events and ignores heartbeats", () => {
    const parser = new SseParser();
    const out = parser.push(
      ': connected\n\nevent: draft.patched\ndata: {"event":"draft.patched"}\n\n: ping\n\n',
    );
    expect(out).toEqual([{ event: "draft.patched", data: '{"event":"draft.patched"}' }]);
  });

  it("joins a message that arrives in pieces", () => {
    const parser = new SseParser();
    expect(parser.push("event: resync\nda")).toEqual([]);
    expect(parser.push("ta: x\n")).toEqual([]);
    expect(parser.push("\n")).toEqual([{ event: "resync", data: "x" }]);
  });

  it("handles CRLF line ends", () => {
    expect(new SseParser().push("event: a\r\ndata: b\r\n\r\n")).toEqual([
      { event: "a", data: "b" },
    ]);
  });
});

describe("parseEvent", () => {
  it("returns the payload, or null when it is not an event", () => {
    expect(parseEvent({ event: "x", data: '{"event":"commit.done","version":3}' })).toMatchObject({
      version: 3,
    });
    expect(parseEvent({ event: "x", data: "not json" })).toBeNull();
    expect(parseEvent({ event: "x", data: "[1]" })).toBeNull();
  });
});

function streamOf(...chunks: string[]): Response {
  const encoder = new TextEncoder();
  return new Response(
    new ReadableStream({
      start(controller) {
        for (const chunk of chunks) controller.enqueue(encoder.encode(chunk));
        controller.close();
      },
    }),
  );
}

describe("streamEvents", () => {
  it("sends the token in a header, reports events and resyncs on `resync`", async () => {
    const controller = new AbortController();
    const events: CoreEvent[] = [];
    const onResync = vi.fn();
    const fetchFn = vi
      .fn()
      .mockResolvedValue(
        streamOf(
          'event: commit.done\ndata: {"event":"commit.done"}\n\n',
          'event: resync\ndata: {"event":"resync"}\n\n',
        ),
      );
    const done = streamEvents(
      "tok",
      {
        onEvent: (e) => {
          events.push(e);
        },
        onResync: () => {
          onResync();
          controller.abort();
        },
        onStatus: () => {},
      },
      controller.signal,
      fetchFn,
      1,
    );
    await done;
    expect(fetchFn.mock.calls[0]?.[0]).toBe("/v1/events");
    expect(fetchFn.mock.calls[0]?.[1].headers.Authorization).toBe("Bearer tok");
    expect(events.map((e) => e.event)).toEqual(["commit.done"]);
    expect(onResync).toHaveBeenCalledTimes(1);
  });

  it("reconnects after the stream drops and asks for a resync", async () => {
    const controller = new AbortController();
    const statuses: string[] = [];
    const onResync = vi.fn(() => controller.abort());
    const fetchFn = vi
      .fn()
      .mockImplementationOnce(() => Promise.resolve(streamOf(": connected\n\n")))
      .mockRejectedValueOnce(new Error("network down"))
      .mockImplementation(() => Promise.resolve(streamOf(": connected\n\n")));
    await streamEvents(
      "t",
      { onEvent: () => {}, onResync, onStatus: (s) => statuses.push(s) },
      controller.signal,
      fetchFn,
      1,
    );
    expect(fetchFn).toHaveBeenCalledTimes(3);
    expect(statuses).toContain("closed");
    expect(onResync).toHaveBeenCalledTimes(1);
  });
});
