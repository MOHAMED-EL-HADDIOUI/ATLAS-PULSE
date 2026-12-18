"use client";

import { useMemo, useRef, useState } from "react";
import { Activity, Pause, Play, X } from "lucide-react";
import { bucketLabel, cx, formatDate } from "@/lib/format";
import { translate } from "@/lib/i18n";
import { controller } from "@/store/controller";
import { useAtlas } from "@/store/useAtlas";

export default function TimelineBar() {
  const locale = useAtlas((s) => s.uiLocale);
  const result = useAtlas((s) => s.result);
  const timelineFilter = useAtlas((s) => s.timelineFilter);
  const timelinePlaying = useAtlas((s) => s.timelinePlaying);
  const searchStatus = useAtlas((s) => s.searchStatus);
  const parsedQuery = useAtlas((s) => s.parsedQuery);
  const countries = useAtlas((s) => s.countries);
  const selectedCountry = useAtlas((s) => s.selectedCountry);
  const barsRef = useRef<HTMLDivElement>(null);
  const draggingRef = useRef(false);
  const [hoverIdx, setHoverIdx] = useState<number | null>(null);
  const t = (key: string, vars?: Record<string, string | number>) => translate(locale, key, vars);

  const timeline = result?.timeline || null;
  const points = timeline?.points || [];
  const granularity = timeline?.granularity || "1d";
  const tz = parsedQuery?.timezone || countries.find((c) => c.code === selectedCountry)?.timezone || timeline?.timezone || "UTC";

  const maxCount = useMemo(() => Math.max(1, ...points.map((p) => p.count)), [points]);
  const activeIndex = timelineFilter ? Math.min(Math.max(timelineFilter.index, 0), Math.max(0, points.length - 1)) : -1;
  const activePoint = activeIndex >= 0 ? points[activeIndex] : null;

  const idxFromClientX = (clientX: number): number => {
    const el = barsRef.current;
    if (!el || points.length === 0) return 0;
    const rect = el.getBoundingClientRect();
    const ratio = Math.min(0.9999, Math.max(0, (clientX - rect.left) / Math.max(1, rect.width)));
    return Math.floor(ratio * points.length);
  };

  const applyIndex = (idx: number, mode: "bucket" | "upto" = "bucket") => {
    const next = Math.min(Math.max(idx, 0), points.length - 1);
    const cur = useAtlas.getState().timelineFilter;
    if (mode === "bucket" && cur && cur.mode === "bucket" && cur.index === next) return;
    if (cur && cur.mode === mode && cur.index === next) return;
    controller.setTimelineFilter({ mode, index: next });
  };

  const onPointerDown = (e: React.PointerEvent<HTMLDivElement>) => {
    if (points.length === 0) return;
    e.preventDefault();
    barsRef.current?.focus();
    try {
      barsRef.current?.setPointerCapture(e.pointerId);
    } catch {
      // ignore
    }
    draggingRef.current = true;
    const idx = idxFromClientX(e.clientX);
    const cur = useAtlas.getState().timelineFilter;
    // Clicking the already-selected bucket clears the filter.
    if (cur && cur.mode === "bucket" && cur.index === idx && !timelinePlaying) {
      controller.setTimelineFilter(null);
      draggingRef.current = false;
      return;
    }
    applyIndex(idx, "bucket");
  };
  const onPointerMove = (e: React.PointerEvent<HTMLDivElement>) => {
    if (points.length === 0) return;
    const idx = idxFromClientX(e.clientX);
    setHoverIdx(idx);
    if (draggingRef.current && !timelinePlaying) {
      applyIndex(idx, "bucket");
    }
  };
  const onPointerUp = (e: React.PointerEvent<HTMLDivElement>) => {
    draggingRef.current = false;
    try {
      barsRef.current?.releasePointerCapture(e.pointerId);
    } catch {
      // ignore
    }
  };

  const onKeyDown = (e: React.KeyboardEvent<HTMLDivElement>) => {
    if (points.length === 0) return;
    const cur = useAtlas.getState().timelineFilter;
    if (e.key === "ArrowRight" || e.key === "ArrowUp") {
      e.preventDefault();
      if (!cur) applyIndex(0, "bucket");
      else applyIndex(Math.min(cur.index + 1, points.length - 1), cur.mode === "upto" ? "upto" : "bucket");
    } else if (e.key === "ArrowLeft" || e.key === "ArrowDown") {
      e.preventDefault();
      if (!cur) applyIndex(0, "bucket");
      else applyIndex(Math.max(cur.index - 1, 0), cur.mode === "upto" ? "upto" : "bucket");
    } else if (e.key === "Home") {
      e.preventDefault();
      applyIndex(0, cur?.mode === "upto" ? "upto" : "bucket");
    } else if (e.key === "End") {
      e.preventDefault();
      applyIndex(points.length - 1, cur?.mode === "upto" ? "upto" : "bucket");
    } else if (e.key === "Escape" || e.key === "Delete" || e.key === "Backspace") {
      e.preventDefault();
      controller.setTimelineFilter(null);
    } else if (e.key === " " || e.key === "Enter") {
      e.preventDefault();
      if (cur) applyIndex(cur.index, cur.mode === "upto" ? "bucket" : "upto");
    }
  };

  const windowLabel = timeline
    ? `${formatDate(timeline.window_start || timeline.start, tz, locale, "short")} → ${formatDate(timeline.window_end || timeline.end, tz, locale, "short")} · ${timeline.timezone || tz}`
    : "";

  const axisLabels = useMemo(() => {
    if (points.length === 0) return [] as string[];
    const picks = points.length <= 2 ? points : [points[0], points[Math.floor(points.length / 2)], points[points.length - 1]];
    return picks.map((p) => bucketLabel(p, tz, locale, granularity));
  }, [points, tz, locale, granularity]);

  const hoverPoint = hoverIdx !== null && hoverIdx >= 0 && hoverIdx < points.length ? points[hoverIdx] : null;
  const hoverPct = hoverPoint ? ((hoverIdx! + 0.5) / points.length) * 100 : 0;

  return (
    <div className="timeline-shell glass-soft" data-testid="timeline">
      <div className="timeline-top">
        <span className="timeline-title">
          <Activity size={11} aria-hidden="true" /> {t("timeline.title")}
        </span>
        {timelineFilter && activePoint && (
          <button type="button" className="timeline-clear" onClick={() => controller.setTimelineFilter(null)} title={t("panel.clearFilter")}>
            <X size={10} aria-hidden="true" /> {t("panel.clearFilter")}
          </button>
        )}
        <span className="timeline-window">{windowLabel}</span>
      </div>

      {points.length > 0 ? (
        <>
          <div className="timeline-body">
            <button
              type="button"
              className={cx("timeline-play", timelinePlaying && "playing")}
              onClick={() => controller.togglePlayback()}
              aria-label={timelinePlaying ? t("timeline.pause") : t("timeline.play")}
              title={timelinePlaying ? t("timeline.pause") : t("timeline.play")}
              data-testid="timeline-play"
            >
              {timelinePlaying ? <Pause size={13} aria-hidden="true" /> : <Play size={13} aria-hidden="true" />}
            </button>
            <div
              ref={barsRef}
              className="timeline-bars"
              dir="ltr"
              tabIndex={0}
              role="slider"
              aria-label={t("timeline.title")}
              aria-valuemin={0}
              aria-valuemax={Math.max(0, points.length - 1)}
              aria-valuenow={activeIndex >= 0 ? activeIndex : 0}
              aria-valuetext={
                activePoint ? t("timeline.bucket", { label: bucketLabel(activePoint, tz, locale, granularity), count: activePoint.count }) : t("timeline.all")
              }
              onPointerDown={onPointerDown}
              onPointerMove={onPointerMove}
              onPointerUp={onPointerUp}
              onPointerCancel={onPointerUp}
              onPointerLeave={() => {
                setHoverIdx(null);
                draggingRef.current = false;
              }}
              onKeyDown={onKeyDown}
              title={t("timeline.keyboard")}
            >
              {hoverPoint && (
                <div className="timeline-tooltip" style={{ left: `${hoverPct}%` }}>
                  {t("timeline.bucket", { label: bucketLabel(hoverPoint, tz, locale, granularity), count: hoverPoint.count })}
                </div>
              )}
              {points.map((p, i) => {
                const h = p.count > 0 ? Math.max(10, Math.round((p.count / maxCount) * 100)) : 5;
                const selected = timelineFilter?.mode === "bucket" && activeIndex === i;
                const inRange = timelineFilter?.mode === "upto" && i <= activeIndex;
                const dim = Boolean(timelineFilter) && !selected && !inRange;
                const hovered = hoverIdx === i;
                return (
                  <div
                    key={`${p.start}-${i}`}
                    className={cx("tl-bar", p.count > 0 && "has-data", selected && "selected", inRange && "in-range", dim && "dim")}
                    style={{
                      height: `${h}%`,
                      outline: hovered && p.count > 0 ? "1px solid rgba(159,232,251,0.65)" : undefined,
                      outlineOffset: 1,
                    }}
                  />
                );
              })}
            </div>
          </div>
          <div className="timeline-axis" dir="ltr" aria-hidden="true">
            {axisLabels.map((lbl, i) => (
              <span key={i}>{lbl}</span>
            ))}
          </div>
        </>
      ) : (
        <div className="loading-copy" style={{ padding: "4px 2px 2px", color: "var(--muted)", fontSize: 11.5 }}>
          <span>{searchStatus === "searching" ? `${t("stage.cluster_rank")}…` : t("timeline.noData")}</span>
        </div>
      )}
    </div>
  );
}
