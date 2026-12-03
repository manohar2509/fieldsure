import { describe, expect, it, vi } from "vitest";
import type { PlaybackCommand } from "./playback.worklet";

describe("playback worklet", () => {
  it("tags completed audio with its generation and aborts an overflowing generation", async () => {
    type Processor = {
      port: {
        onmessage: (event: { data: PlaybackCommand }) => void;
        postMessage: ReturnType<typeof vi.fn>;
      };
      process(inputs: Float32Array[][], outputs: Float32Array[][]): boolean;
    };
    let create!: new () => Processor;
    vi.stubGlobal("sampleRate", 8);
    vi.stubGlobal(
      "AudioWorkletProcessor",
      class {
        port = { onmessage: () => {}, postMessage: vi.fn() };
      },
    );
    vi.stubGlobal("registerProcessor", (_name: string, implementation: new () => Processor) => {
      create = implementation;
    });
    await import("./playback.worklet");
    const processor = new create();
    const send = (data: PlaybackCommand) => processor.port.onmessage({ data });
    const playBlock = () => processor.process([], [[new Float32Array(4)]]);
    send({ type: "begin", id: "first" });
    send({ type: "push", samples: new Float32Array(2) });
    playBlock();
    playBlock();
    expect(processor.port.postMessage).toHaveBeenCalledWith({ type: "done", id: "first" });
    processor.port.postMessage.mockClear();
    send({ type: "begin", id: "overflowing" });
    send({ type: "push", samples: new Float32Array(13) });
    playBlock();
    playBlock();
    expect(processor.port.postMessage.mock.calls).toEqual([
      [{ type: "overflow", id: "overflowing" }],
    ]);
    send({ type: "push", samples: new Float32Array(2) });
    playBlock();
    playBlock();
    expect(processor.port.postMessage).toHaveBeenCalledTimes(1);
    send({ type: "begin", id: "retry" });
    send({ type: "push", samples: new Float32Array(2) });
    playBlock();
    playBlock();
    expect(processor.port.postMessage).toHaveBeenLastCalledWith({ type: "done", id: "retry" });
  });
});
