// Quantities are integer base units: grams or pieces. They become kg or pieces here, for display
// only. Nothing on the client computes with the displayed value.

export type Unit = "g" | "pc";

const trimmed = new Intl.NumberFormat("en-IN", { maximumFractionDigits: 3 });

export function formatQty(qty: number, unit: Unit | string): string {
  if (!Number.isSafeInteger(qty)) throw new RangeError(`qty must be an integer, got ${qty}`);
  if (unit === "g") {
    return qty >= 1000 ? `${trimmed.format(qty / 1000)} kg` : `${qty} g`;
  }
  if (unit === "pc") return `${qty} ${qty === 1 ? "piece" : "pieces"}`;
  return `${qty} ${unit}`;
}
