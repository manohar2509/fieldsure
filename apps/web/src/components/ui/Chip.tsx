import type { ReactNode } from "react";

export type Tone = "neutral" | "ok" | "warn" | "stop" | "info" | "speak";

const CLASS: Record<Tone, string> = {
  neutral: "chip",
  ok: "chip chip-ok",
  warn: "chip chip-warn",
  stop: "chip chip-stop",
  info: "chip chip-info",
  speak: "chip chip-speak",
};

// A status chip. The words carry the meaning; the colour only backs them up.
export function Chip({ tone = "neutral", children }: { tone?: Tone; children: ReactNode }) {
  return <span className={CLASS[tone]}>{children}</span>;
}
