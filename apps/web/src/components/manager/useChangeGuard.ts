import { useEffect, useState } from "react";

// True for one second after what is on screen changes to another request or version, so a tap
// meant for the old order cannot land on the new one. The first request shown is not guarded.
export function useChangeGuard(key: string | null, ms = 1000): boolean {
  const [seen, setSeen] = useState(key);
  const [guarded, setGuarded] = useState(false);
  if (key !== seen) {
    setSeen(key);
    setGuarded(key !== null && seen !== null);
  }
  useEffect(() => {
    if (!guarded) return;
    const timer = setTimeout(() => setGuarded(false), ms);
    return () => clearTimeout(timer);
  }, [guarded, key, ms]);
  return guarded;
}
