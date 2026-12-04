// How one action row reads on the timeline. The summary and the reason come from the server in
// plain words; this only adds the label, the tone and the refusal sentence.

import type { AgentAction } from "./api";

export type Tone = "neutral" | "ok" | "warn" | "stop" | "info";

const LABEL: Record<AgentAction["kind"], string> = {
  heard: "Heard",
  tool_call: "Agent asked",
  decision: "Server decided",
  human: "Person",
  confirmation: "Confirmation",
  commit: "Saved",
  erp: "Office system",
};

export function kindLabel(action: AgentAction): string {
  return LABEL[action.kind] ?? action.kind;
}

export function tone(action: AgentAction): Tone {
  if (action.outcome === "refused") return "stop";
  if (action.outcome === "allowed") return "ok";
  return action.kind === "human" ? "warn" : "neutral";
}

// "Refused: there is not enough stock (INSUFFICIENT_STOCK)". The code stays for the engineers.
export function refusalLine(action: AgentAction): string | null {
  if (action.outcome !== "refused") return null;
  const why = action.reason ? `: ${action.reason}` : "";
  return `Refused${why}${action.code ? ` (${action.code})` : ""}`;
}
