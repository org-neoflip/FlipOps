export function FlipOpsLogo({ size = 34 }: { size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 32 32" role="img" aria-label="FlipOps">
      <defs>
        <linearGradient id="flipops-logo-g" x1="0" y1="0" x2="1" y2="1">
          <stop offset="0" stopColor="#4F46E5" />
          <stop offset="1" stopColor="#0E9F8E" />
        </linearGradient>
      </defs>
      <rect width="32" height="32" rx="8" fill="url(#flipops-logo-g)" />
      <path d="M6 24.5h20" stroke="rgba(255,255,255,0.30)" strokeWidth="1.6" strokeLinecap="round" />
      <path d="M7.5 20.5 13 15.5l3.5 3 6-7.5" fill="none" stroke="#fff" strokeWidth="2.6" strokeLinecap="round" strokeLinejoin="round" />
      <circle cx="22.5" cy="11" r="2.4" fill="#fff" />
      <circle cx="22.5" cy="11" r="4.4" fill="none" stroke="rgba(255,255,255,0.45)" strokeWidth="1.2" />
    </svg>
  )
}
