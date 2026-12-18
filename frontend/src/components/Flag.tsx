"use client";

import { useState } from "react";
import { cx } from "@/lib/format";

/**
 * Crisp SVG flag from the local /flags set (vendored from lipis/flag-icons, MIT).
 * Falls back to the registry's emoji flag when an asset is missing.
 */
export default function Flag({
  code,
  emoji,
  size = 16,
  className,
  rounded = true,
}: {
  code: string | null | undefined;
  emoji?: string | null;
  size?: number;
  className?: string;
  rounded?: boolean;
}) {
  const [failed, setFailed] = useState(false);
  const cc = (code || "").toLowerCase();
  const height = Math.max(9, Math.round(size * 0.72));
  if (!cc || failed) {
    return (
      <span
        className={cx("flag-emoji", className)}
        style={{ fontSize: size, lineHeight: 1, display: "inline-flex", alignItems: "center", justifyContent: "center", flexShrink: 0 }}
        aria-hidden="true"
      >
        {emoji || "🌍"}
      </span>
    );
  }
  return (
    <img
      className={cx("flag-img", className)}
      src={`/flags/${cc}.svg`}
      width={size}
      height={height}
      alt=""
      aria-hidden="true"
      loading="lazy"
      decoding="async"
      draggable={false}
      onError={() => setFailed(true)}
      style={{
        display: "inline-block",
        width: size,
        height,
        objectFit: "cover",
        flexShrink: 0,
        borderRadius: rounded ? Math.max(2, Math.round(size * 0.14)) : 0,
        boxShadow: "0 0 0 1px rgba(255,255,255,0.14)",
        verticalAlign: "-0.12em",
      }}
    />
  );
}
