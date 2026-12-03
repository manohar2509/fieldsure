// PCM helpers: float samples (-1 to 1) from the Web Audio API to and from 16 bit integers, a
// streaming resampler, and a chunker that cuts audio into fixed frames.

export function floatToInt16(input: Float32Array): Int16Array {
  const out = new Int16Array(input.length);
  for (let i = 0; i < input.length; i++) {
    const s = Math.max(-1, Math.min(1, input[i] ?? 0));
    out[i] = s < 0 ? Math.round(s * 0x8000) : Math.round(s * 0x7fff);
  }
  return out;
}

export function int16ToFloat(input: Int16Array): Float32Array {
  const out = new Float32Array(input.length);
  for (let i = 0; i < input.length; i++) out[i] = (input[i] ?? 0) / 0x8000;
  return out;
}

// Linear interpolation that keeps its position between calls, so audio arriving in small
// pieces comes out as one continuous signal.
export class StreamResampler {
  private readonly step: number;
  private position = 0; // next output sample, in input samples, relative to `last`
  private last = 0; // final input sample of the previous call

  constructor(fromRate: number, toRate: number) {
    this.step = fromRate / toRate;
  }

  process(input: Float32Array): Float32Array {
    if (this.step === 1) return input;
    const out: number[] = [];
    // Index -1 is the carried sample, index 0 is input[0].
    while (this.position < input.length - 1) {
      const index = Math.floor(this.position);
      const frac = this.position - index;
      const a = index < 0 ? this.last : (input[index] ?? 0);
      const b = input[index + 1] ?? 0;
      out.push(a + (b - a) * frac);
      this.position += this.step;
    }
    this.position -= input.length;
    this.last = input[input.length - 1] ?? this.last;
    return Float32Array.from(out);
  }
}

// Collects samples and hands back whole frames of `frameSize`.
export class FrameChunker {
  private pending = new Int16Array(0);

  constructor(private readonly frameSize: number) {}

  push(samples: Int16Array): Int16Array[] {
    const joined = new Int16Array(this.pending.length + samples.length);
    joined.set(this.pending);
    joined.set(samples, this.pending.length);
    const frames: Int16Array[] = [];
    let offset = 0;
    for (; offset + this.frameSize <= joined.length; offset += this.frameSize) {
      frames.push(joined.slice(offset, offset + this.frameSize));
    }
    this.pending = joined.slice(offset);
    return frames;
  }
}

// Little endian bytes, as the voice socket expects.
export function int16ToBytes(samples: Int16Array): ArrayBuffer {
  const buffer = new ArrayBuffer(samples.length * 2);
  const view = new DataView(buffer);
  samples.forEach((s, i) => view.setInt16(i * 2, s, true));
  return buffer;
}

export function bytesToInt16(buffer: ArrayBuffer): Int16Array {
  const view = new DataView(buffer, 0, buffer.byteLength - (buffer.byteLength % 2));
  const out = new Int16Array(view.byteLength / 2);
  for (let i = 0; i < out.length; i++) out[i] = view.getInt16(i * 2, true);
  return out;
}
