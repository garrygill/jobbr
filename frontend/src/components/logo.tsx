export function Logo({ size = 28, word = true }: { size?: number; word?: boolean }) {
  return (
    <span className="inline-flex items-center gap-2">
      <svg width={size} height={size} viewBox="0 0 32 32" aria-hidden>
        <rect width="32" height="32" rx="9" className="fill-accent" />
        <path d="M19 8v10.5a4.5 4.5 0 0 1-9 0" fill="none" className="stroke-accent-fg" strokeWidth="3" strokeLinecap="round" />
        <circle cx="22.5" cy="22.5" r="2" className="fill-accent-fg" />
      </svg>
      {word && <span className="text-[17px] font-semibold tracking-tight">Jobbr</span>}
    </span>
  );
}
