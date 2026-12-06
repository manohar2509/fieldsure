import type { ReactNode } from "react";

// A small set of line icons, drawn inline so the app needs no icon library. They are decorative:
// the button or label next to them carries the meaning.
const PATHS: Record<string, ReactNode> = {
  back: <path d="M15 5l-7 7 7 7" />,
  menu: <path d="M4 7h16M4 12h16M4 17h16" />,
  phone: (
    <path d="M6.5 4h3l1.5 4-2 1.5a11 11 0 005.5 5.5L16 13l4 1.5v3a2 2 0 01-2 2A14 14 0 014.500 6a2 2 0 012-2z" />
  ),
  forward: <path d="M9 5l7 7-7 7" />,
  down: <path d="M6 9l6 6 6-6" />,
  check: <path d="M5 12.5l4.5 4.5L19 7.5" />,
  close: <path d="M6 6l12 12M18 6L6 18" />,
  mic: (
    <>
      <rect x="9" y="3" width="6" height="11" rx="3" />
      <path d="M5.5 11a6.5 6.5 0 0013 0M12 17.5V21" />
    </>
  ),
  clock: (
    <>
      <circle cx="12" cy="12" r="8.5" />
      <path d="M12 7.5V12l3 2" />
    </>
  ),
  chat: <path d="M4 5.5h16v10H12l-4.5 3.5v-3.5H4z" />,
  inbox: (
    <>
      <path d="M4 13l2.5-7h11L20 13v5H4z" />
      <path d="M4 13h5l1 2h4l1-2h5" />
    </>
  ),
  users: (
    <>
      <circle cx="9" cy="8.5" r="3.5" />
      <path d="M2.5 20a6.5 6.5 0 0113 0M16 5.2a3.5 3.5 0 010 6.6M18 14.5a6 6 0 013.5 5.5" />
    </>
  ),
  micOff: (
    <>
      <rect x="9" y="3" width="6" height="11" rx="3" />
      <path d="M5.5 11a6.5 6.5 0 0013 0M12 17.5V21M4 4l16 16" />
    </>
  ),
  hearing: <path d="M5 10v4M9 7v10M13 4v16M17 8v8M21 11v2" />,
  speaker: (
    <>
      <path d="M4 9.5h3.5L12 6v12l-4.5-3.5H4z" />
      <path d="M15.5 9a4 4 0 010 6M18 6.5a7.5 7.5 0 010 11" />
    </>
  ),
  dots: <path d="M6 12h.01M12 12h.01M18 12h.01" strokeWidth="3.5" />,
  ring: <path d="M12 3.5a8.5 8.5 0 108.5 8.5" />,
  ringBroken: (
    <path d="M12 3.5a8.5 8.5 0 016.5 3M20 11a8.5 8.5 0 01-2 6.5M14 20.3A8.5 8.5 0 013.7 14M3.5 10a8.5 8.5 0 013-5" />
  ),
  checkRing: (
    <>
      <circle cx="12" cy="12" r="8.5" />
      <path d="M8 12.5l3 3 5-6" />
    </>
  ),
  warning: <path d="M12 4l9 16H3zM12 10v4.5M12 17.5h.01" />,
  pulse: <path d="M3 12h4l2.5-6 4 12 2.5-6H21" />,
  chart: <path d="M5 20V10M12 20V4M19 20v-7" />,
  plus: <path d="M12 6v12M6 12h12" />,
  swap: <path d="M5 9h13l-3-3M19 15H6l3 3" />,
  alert: <path d="M12 6.5v7M12 17.4h.01" strokeWidth="2.6" />,
};

export type IconName = keyof typeof PATHS;

export function Icon({ name, size = 20 }: { name: IconName; size?: number }) {
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="2"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
      focusable="false"
    >
      {PATHS[name]}
    </svg>
  );
}
