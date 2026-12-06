// One part can come from several places (S1d). The server stores each portion as its own line;
// the screens show one row per part with the split in words. Display only: integers throughout.

export interface PortionLine {
  part_id: string;
  qty: number;
  amount_paise: number;
}

export interface PartGroup<T extends PortionLine> {
  // The first portion, with the quantity and the amount of the whole part.
  line: T;
  portions: T[];
}

export function groupByPart<T extends PortionLine>(lines: T[]): PartGroup<T>[] {
  const groups = new Map<string, T[]>();
  for (const line of lines) groups.set(line.part_id, [...(groups.get(line.part_id) ?? []), line]);
  return [...groups.values()].map((portions) => ({
    line: {
      ...portions[0],
      qty: portions.reduce((sum, p) => sum + p.qty, 0),
      amount_paise: portions.reduce((sum, p) => sum + p.amount_paise, 0),
    } as T,
    portions,
  }));
}

// "2 from van · 3 from depot · 1 to be ordered". `place` says one portion's source in words.
export function splitWords<T extends PortionLine>(
  portions: T[],
  qtyText: (qty: number) => string,
  place: (portion: T) => string,
): string {
  return portions.map((p) => [qtyText(p.qty), place(p)].filter(Boolean).join(" ")).join(" · ");
}
