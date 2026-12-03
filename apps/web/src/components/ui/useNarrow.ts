import { useEffect, useState } from "react";

// Tables become stacked cards below this width, in pixels. Matches the 40rem in components.css.
export const NARROW_PX = 640;

export const narrowQuery = `(max-width: ${NARROW_PX - 1}px)`;

// True on a phone-width screen. Without matchMedia (old browsers, tests) it says "wide".
export function useNarrow(): boolean {
  const read = () =>
    typeof window.matchMedia === "function" ? window.matchMedia(narrowQuery).matches : false;
  const [narrow, setNarrow] = useState(read);
  useEffect(() => {
    if (typeof window.matchMedia !== "function") return;
    const query = window.matchMedia(narrowQuery);
    const onChange = () => setNarrow(query.matches);
    onChange();
    query.addEventListener("change", onChange);
    return () => query.removeEventListener("change", onChange);
  }, []);
  return narrow;
}
