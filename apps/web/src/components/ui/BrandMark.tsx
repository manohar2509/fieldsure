// The FieldSure mark: a rounded square with a voice waveform that ends in a tick. Drawn inline so
// it needs no image file. The colours come from the surrounding CSS.
export function BrandMark({ size = 28 }: { size?: number }) {
  return (
    <svg
      className="brand-glyph"
      width={size}
      height={size}
      viewBox="0 0 32 32"
      aria-hidden="true"
      focusable="false"
    >
      <rect className="brand-glyph-bg" width="32" height="32" rx="8" />
      <g
        className="brand-glyph-fg"
        fill="none"
        strokeWidth="2.6"
        strokeLinecap="round"
        strokeLinejoin="round"
      >
        <path d="M7 14v4M11.5 10.5v11M16 7.5v17" />
        <path d="M20.5 16.5l3 3 5-6.5" />
      </g>
    </svg>
  );
}
