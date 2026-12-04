/** Hunt mark: a laptop with a magnifying glass (job search on screen). Original artwork, also used as favicon.svg. */
export function Logo({ size = 18 }: { size?: number }) {
  return (
    <svg width={size} height={size} viewBox="4 10 56 46" fill="none" aria-hidden="true">
      <rect x="9" y="13" width="36" height="25" rx="3.5" stroke="currentColor" strokeWidth="3.5" />
      <path d="M15 21h15M15 27h9" stroke="currentColor" strokeWidth="3" strokeLinecap="round" opacity=".55" />
      <path d="M5 44h44" stroke="currentColor" strokeWidth="3.5" strokeLinecap="round" />
      <circle cx="43" cy="39" r="9.5" fill="var(--card, #121821)" stroke="var(--foreground, #e9eef6)" strokeWidth="3.5" />
      <path d="M50 46l7.5 7.5" stroke="var(--foreground, #e9eef6)" strokeWidth="4.5" strokeLinecap="round" />
    </svg>
  );
}
