interface BrandMarkProps {
  size?: number;
  className?: string;
}

/** The ReconFlow mark: an invoice tile and a payment tile joined by a match pill. */
export function BrandMark({ size = 30, className }: BrandMarkProps) {
  return (
    <svg
      className={className}
      width={size}
      height={size}
      viewBox="0 0 96 96"
      role="img"
      aria-label="ReconFlow"
    >
      <rect x="6" y="22" width="38" height="52" rx="9" fill="#534AB7" />
      <rect x="52" y="22" width="38" height="52" rx="9" fill="#1D9E75" />
      <line x1="14" y1="36" x2="30" y2="36" stroke="#CECBF6" strokeWidth="4" strokeLinecap="round" />
      <line x1="66" y1="36" x2="82" y2="36" stroke="#9FE1CB" strokeWidth="4" strokeLinecap="round" />
      <rect x="32" y="40" width="32" height="16" rx="8" fill="#26215C" />
      <path d="M42 48l4 4 8-9" stroke="#fff" strokeWidth="3.5" fill="none" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  );
}
