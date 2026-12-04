// What the technician screen says when the server refuses something the agent asked for.
// The words come from the code, never from text the model wrote.

export type RefusalView =
  { kind: "unsure" } | { kind: "blocked"; key: "stale" | "duplicate" | "stock" | "state" };

export function refusalView(code: string): RefusalView | null {
  switch (code) {
    case "CLARIFY":
    case "QTY_OUT_OF_RANGE":
      return { kind: "unsure" };
    case "STALE_VERSION":
    case "STALE_TURN":
    case "STALE_SESSION":
      return { kind: "blocked", key: "stale" };
    case "DUPLICATE_OPERATION":
    case "DUPLICATE_LINE":
      return { kind: "blocked", key: "duplicate" };
    case "INSUFFICIENT_STOCK":
    case "STOCK_CONFLICT":
      return { kind: "blocked", key: "stock" };
    case "ILLEGAL_STATE":
      return { kind: "blocked", key: "state" };
    default:
      return null;
  }
}

export interface HeardPart {
  text: string;
  number: boolean;
}

const NUMBER_WORDS =
  "ek|do|teen|char|chaar|paanch|panch|chhe|saat|aath|nau|das|adha|aadha|dhai|dedh|" +
  "okati|renDu|rendu|moodu|nalugu|aidu|aaru|edu|enimidi|tommidi|padi|" +
  "one|two|three|four|five|six|seven|eight|nine|ten|half";
const NUMBER = new RegExp(`\\d+(?:[.,]\\d+)?|\\b(?:${NUMBER_WORDS})\\b`, "gi");

// Splits what was heard so the numbers can be shown in bold. The part name is not marked.
export function markNumbers(text: string): HeardPart[] {
  const parts: HeardPart[] = [];
  let last = 0;
  for (const match of text.matchAll(NUMBER)) {
    const at = match.index ?? 0;
    if (at > last) parts.push({ text: text.slice(last, at), number: false });
    parts.push({ text: match[0], number: true });
    last = at + match[0].length;
  }
  if (last < text.length) parts.push({ text: text.slice(last), number: false });
  return parts;
}
