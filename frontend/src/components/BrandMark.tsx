import { cx } from "@/lib/format";

export default function BrandMark({ className, size = 36 }: { className?: string; size?: number }) {
  const gid = "bm";
  return (
    <svg
      className={cx("brand-mark", className)}
      width={size}
      height={size}
      viewBox="0 0 64 64"
      fill="none"
      aria-hidden="true"
    >
      <defs>
        <radialGradient id={`${gid}-sphere`} cx="38%" cy="32%" r="75%">
          <stop offset="0%" stopColor="#12304e" />
          <stop offset="55%" stopColor="#0a182b" />
          <stop offset="100%" stopColor="#040912" />
        </radialGradient>
        <linearGradient id={`${gid}-ring`} x1="0%" y1="0%" x2="100%" y2="100%">
          <stop offset="0%" stopColor="#43D9FF" />
          <stop offset="100%" stopColor="#5088FF" />
        </linearGradient>
        <linearGradient id={`${gid}-pulse`} x1="0%" y1="0%" x2="0%" y2="100%">
          <stop offset="0%" stopColor="#9BEBFF" />
          <stop offset="100%" stopColor="#43D9FF" />
        </linearGradient>
      </defs>
      <circle cx="32" cy="32" r="29.5" fill={`url(#${gid}-sphere)`} stroke={`url(#${gid}-ring)`} strokeWidth="1.4" />
      <ellipse cx="32" cy="32" rx="29.5" ry="12" fill="none" stroke="rgba(148,190,230,0.26)" strokeWidth="0.9" transform="rotate(-18 32 32)" />
      <ellipse cx="32" cy="32" rx="12" ry="29.5" fill="none" stroke="rgba(148,190,230,0.18)" strokeWidth="0.9" transform="rotate(24 32 32)" />
      <path
        d="M17 24c3-5 9-7 14-6 4 1 5 4 3 7-1 3-4 4-6 7-2 2-4 5-7 4-4-1-6-8-4-12z"
        fill="rgba(67,217,255,0.16)"
        stroke="rgba(67,217,255,0.45)"
        strokeWidth="0.7"
      />
      <path
        d="M36 30c3-1 8 0 10 3 2 3 1 8-2 10-3 3-7 4-9 2-2-3 0-6-1-9-1-2-1-5 2-6z"
        fill="rgba(80,136,255,0.16)"
        stroke="rgba(80,136,255,0.42)"
        strokeWidth="0.7"
      />
      <path
        d="M8 40h11l3-9 4 16 4-21 4 16 3-9h12"
        fill="none"
        stroke={`url(#${gid}-pulse)`}
        strokeWidth="2.2"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
      <circle cx="21" cy="31" r="1.6" fill="#43D9FF" />
      <circle cx="33" cy="26" r="1.6" fill="#9BEBFF" />
      <circle cx="45" cy="33" r="1.6" fill="#43D9FF" />
    </svg>
  );
}
