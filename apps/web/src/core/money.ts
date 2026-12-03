// Money is integer paise everywhere. It becomes rupees only here, for display.

const rupeeFormat = new Intl.NumberFormat("en-IN");

export function formatRupees(paise: number): string {
  if (!Number.isSafeInteger(paise)) throw new RangeError(`paise must be an integer, got ${paise}`);
  const sign = paise < 0 ? "-" : "";
  const abs = Math.abs(paise);
  const rupees = rupeeFormat.format((abs - (abs % 100)) / 100);
  return `${sign}₹${rupees}.${String(abs % 100).padStart(2, "0")}`;
}

// The same amount for people who read it aloud: no ".00" when the amount is whole rupees, paise
// kept when they are not. Display only, never used for a decision.
export function formatRupeesShort(paise: number): string {
  const full = formatRupees(paise);
  return paise % 100 === 0 ? full.slice(0, -3) : full;
}
