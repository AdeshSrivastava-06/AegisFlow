export function LogoMark({ size = 22 }: { size?: number }) {
  const textSize = Math.max(15, Math.round(size * 0.78));
  return (
    <span className="inline-flex items-center gap-2.5 select-none">
      <svg
        width={size}
        height={size}
        viewBox="0 0 20 20"
        fill="none"
        aria-hidden="true"
      >
        <rect
          x="1.5"
          y="1.5"
          width="17"
          height="17"
          rx="4"
          stroke="var(--text-primary)"
          strokeWidth="1.5"
        />
        <path
          d="M6 10.5L8.75 13.25L14.25 7.25"
          stroke="var(--accent)"
          strokeWidth="1.75"
          strokeLinecap="round"
          strokeLinejoin="round"
        />
      </svg>
      <span
        className="font-semibold tracking-tight"
        style={{ fontSize: `${textSize}px`, color: "var(--text-primary)" }}
      >
        AegisFlow
      </span>
    </span>
  );
}
