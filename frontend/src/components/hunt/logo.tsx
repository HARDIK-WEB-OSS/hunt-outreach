/** Two stacked cards with a check: the swipe deck. Uses the theme's colours, so it fits light and dark. */
export function Logo({ size = 18 }: { size?: number }) {
  return (
    <svg width={size} height={size} viewBox="10 8 44 48" fill="none" aria-hidden="true">
      <rect x="17" y="13" width="26" height="34" rx="5.5" stroke="var(--moss, #a9c4ad)" strokeWidth="2.8" opacity=".65" transform="rotate(-11 30 30)" />
      <g transform="rotate(7 35 34)">
        <rect x="22" y="17" width="26" height="34" rx="5.5" fill="var(--foreground, #efe8dc)" />
        <path d="M28.5 34.5l4.6 4.6 9.2-9.6" stroke="var(--background, #1d1a17)" strokeWidth="3.6" strokeLinecap="round" strokeLinejoin="round" />
      </g>
    </svg>
  );
}
