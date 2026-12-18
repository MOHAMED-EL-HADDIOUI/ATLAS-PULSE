"use client";

import type { CSSProperties } from "react";
import { MapPin } from "lucide-react";
import { categoryColor, cx, formatRelative, truncate } from "@/lib/format";
import { categoryDisplayName, translate } from "@/lib/i18n";
import type { Story, UiLocale } from "@/lib/types";
import { controller } from "@/store/controller";

export function storySummaryText(story: Story): string {
  const ai = story.ai_summary?.neutral_summary;
  const raw = ai || story.summary || "";
  return raw.replace(/^\[DEMO SAMPLE\]\s*/i, "").trim();
}

export default function StoryCard({
  story,
  selected = false,
  index = 0,
  now,
  locale,
  showLocation = true,
}: {
  story: Story;
  selected?: boolean;
  index?: number;
  now: number;
  locale: UiLocale;
  showLocation?: boolean;
}) {
  const t = (key: string, vars?: Record<string, string | number>) => translate(locale, key, vars);
  const color = categoryColor(story.category);
  const summary = storySummaryText(story);
  const style = {
    "--card-accent": color,
    animationDelay: `${Math.min(index, 12) * 26}ms`,
  } as CSSProperties;
  const verifyKey = `verify.${story.verification_status}`;
  const verifyLabel = t(verifyKey) === verifyKey ? story.verification_status : t(verifyKey);

  return (
    <button
      type="button"
      className={cx("story-card", selected && "selected")}
      style={style}
      onClick={() => void controller.openStory(story)}
      data-testid="story-card"
      data-story-id={story.id}
      aria-label={story.title}
    >
      <span className="story-card-inner">
        <span className="story-card-top">
          <span className="story-cat">
            <span className="chip-dot" style={{ background: color }} aria-hidden="true" />
            {categoryDisplayName(story.category, story.category_name || story.category, locale)}
          </span>
          {story.is_demo && <span className="meta-tag amber">{t("panel.demo")}</span>}
          <span className="story-time">{formatRelative(story.published_at, now, locale)}</span>
        </span>
        <span className="story-card-title" dir="auto" style={{ display: "-webkit-box" }}>
          {story.title}
        </span>
        {summary && (
          <span className="story-card-summary" dir="auto" style={{ display: "-webkit-box" }}>
            {truncate(summary, 170)}
          </span>
        )}
        <span className="story-card-foot">
          <span className="src">{story.source_name}</span>
          {story.source_count > 1 && (
            <>
              <span className="dot-sep" aria-hidden="true" />
              <span>
                {story.source_count} {t("common.sources")}
              </span>
            </>
          )}
          {showLocation && story.location ? (
            <span className="story-loc">
              <MapPin size={10} aria-hidden="true" />
              {story.location.name}
            </span>
          ) : null}
          <span className={cx("verify-dot", story.verification_status)} title={story.verification_limitations?.[0] || verifyLabel}>
            {verifyLabel}
          </span>
          <span className="story-score" title={t("story.importance")}>
            <b>{Math.round(story.importance_score)}</b>
          </span>
        </span>
      </span>
    </button>
  );
}
