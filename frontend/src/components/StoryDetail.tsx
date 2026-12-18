"use client";

import { useMemo, type ReactNode } from "react";
import {
  ArrowLeft,
  ArrowRight,
  ArrowUpRight,
  BarChart3,
  Clock,
  ExternalLink,
  FileText,
  Link2,
  MapPin,
  RefreshCw,
  Share2,
  TriangleAlert,
  X,
} from "lucide-react";
import {
  categoryColor,
  cx,
  formatCoord,
  formatDate,
  formatRelative,
  localizedCountryName,
} from "@/lib/format";
import { categoryDisplayName, translate } from "@/lib/i18n";
import type { Story, StoryLocation } from "@/lib/types";
import { controller } from "@/store/controller";
import { useAtlas, type DetailTab } from "@/store/useAtlas";
import MiniMap from "./MiniMap";

const RANK_ORDER = ["relevance", "recency", "corroboration", "source", "geographic"];
const RANK_LABEL_KEYS: Record<string, string> = {
  relevance: "story.rankingRelevance",
  recency: "story.rankingRecency",
  corroboration: "story.rankingCorroboration",
  source: "story.rankingSource",
  geographic: "story.rankingGeographic",
};

function safeUrl(url: string | null | undefined): string {
  if (!url) return "#";
  return /^https?:\/\//i.test(url) ? url : "#";
}

function isDifferentTitle(a: string | null | undefined, b: string | null | undefined): boolean {
  const norm = (s: string) => (s || "").toLowerCase().replace(/\s+/g, " ").trim();
  return Boolean(a && b && norm(a) !== norm(b));
}

function DetailSkeleton() {
  return (
    <div className="detail-body" aria-hidden="true">
      <div style={{ display: "flex", gap: 8, marginBottom: 14 }}>
        <div className="skeleton" style={{ width: 90, height: 18, borderRadius: 7 }} />
        <div className="skeleton" style={{ width: 70, height: 18, borderRadius: 7 }} />
      </div>
      <div className="skeleton" style={{ width: "92%", height: 22, marginBottom: 9 }} />
      <div className="skeleton" style={{ width: "70%", height: 22, marginBottom: 16 }} />
      <div className="skeleton" style={{ width: 210, height: 11, marginBottom: 18 }} />
      <div style={{ display: "flex", gap: 7, marginBottom: 16 }}>
        <div className="skeleton" style={{ width: 150, height: 34, borderRadius: 10 }} />
        <div className="skeleton" style={{ width: 38, height: 34, borderRadius: 10 }} />
        <div className="skeleton" style={{ width: 38, height: 34, borderRadius: 10 }} />
      </div>
      <div className="skeleton" style={{ width: "100%", height: 34, borderRadius: 11, marginBottom: 14 }} />
      <div className="skeleton" style={{ width: "100%", height: 124, borderRadius: 13, marginBottom: 12 }} />
      <div className="skeleton" style={{ width: "100%", height: 190, borderRadius: 13, marginBottom: 12 }} />
      <div className="skeleton" style={{ width: "100%", height: 96, borderRadius: 13 }} />
    </div>
  );
}

function StoryTimelineBlock({ story }: { story: Story }) {
  const locale = useAtlas((s) => s.uiLocale);
  const tz = useAtlas((s) => s.parsedQuery?.timezone || "UTC");
  const t = (key: string) => translate(locale, key);
  const latest = story.updated_at || story.latest_published_at || story.published_at;
  return (
    <div className="block">
      <div className="block-label">
        <Clock size={11} aria-hidden="true" /> {t("story.timeline")}
      </div>
      <div className="story-timeline">
        <div className="tl-row">
          <span className="tl-dot" aria-hidden="true" />
          <div>
            <div className="k">{t("story.timeline.firstPublished")}</div>
            <div className="v">{formatDate(story.published_at, tz, locale, "long")}</div>
            {story.published_at_missing && <div className="disclaimer-note" style={{ marginTop: 2 }}>{t("story.publishedMissing")}</div>}
          </div>
        </div>
        <div className="tl-row">
          <span className="tl-dot" aria-hidden="true" />
          <div>
            <div className="k">{t("story.timeline.latestUpdate")}</div>
            <div className="v">{formatDate(latest, tz, locale, "long")}</div>
          </div>
        </div>
        <div className="tl-row">
          <span className={story.event_at ? "tl-dot amber" : "tl-dot muted"} aria-hidden="true" />
          <div>
            <div className="k">{t("story.timeline.eventDate")}</div>
            <div className="v">{story.event_at ? formatDate(story.event_at, tz, locale, "long") : t("story.notEstablished")}</div>
          </div>
        </div>
        <div className="tl-row">
          <span className="tl-dot muted" aria-hidden="true" />
          <div>
            <div className="k">{t("story.timeline.retrieved")}</div>
            <div className="v">{formatDate(story.retrieved_at, tz, locale, "long")}</div>
          </div>
        </div>
      </div>
    </div>
  );
}

export default function StoryDetail({ mobile = false }: { mobile?: boolean }) {
  const locale = useAtlas((s) => s.uiLocale);
  const selectedStoryId = useAtlas((s) => s.selectedStoryId);
  const selectedStory = useAtlas((s) => s.selectedStory);
  const detail = useAtlas((s) => s.detail);
  const sources = useAtlas((s) => s.sources);
  const detailLoading = useAtlas((s) => s.detailLoading);
  const detailError = useAtlas((s) => s.detailError);
  const detailTab = useAtlas((s) => s.detailTab);
  const setDetailTab = useAtlas((s) => s.setDetailTab);
  const parsedQuery = useAtlas((s) => s.parsedQuery);
  const countries = useAtlas((s) => s.countries);
  const now = Date.now();
  const t = (key: string, vars?: Record<string, string | number>) => translate(locale, key, vars);

  const story: Story | null = detail?.story || selectedStory || null;
  const tz = parsedQuery?.timezone || countries.find((c) => c.code === story?.country_code)?.timezone || "UTC";

  const related = useMemo(() => detail?.related_stories || [], [detail]);

  const goBack = () => {
    controller.closeStory();
    if (mobile) useAtlas.getState().setMobileSheet("half");
  };

  const closeAll = () => {
    controller.closeStory();
  };

  const openOnMap = () => {
    const loc = story?.location;
    if (!loc) return;
    controller.flyToPlace(
      {
        id: loc.id,
        name: loc.name,
        latitude: loc.latitude,
        longitude: loc.longitude,
        precision: loc.precision,
        country_code: loc.country_code,
      },
      7.2,
    );
    if (window.innerWidth < 1024) useAtlas.getState().setMobileSheet("half");
  };

  const header = (
    <div className="detail-head">
      <button type="button" className="icon-button sm" onClick={goBack} aria-label={t("story.back")} title={t("story.back")}>
        {locale === "ar" ? <ArrowRight size={15} /> : <ArrowLeft size={15} />}
      </button>
      <span className="panel-eyebrow" style={{ flex: 1, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>
        {story ? story.source_name : t("story.back")}
      </span>
      {story && (
        <button type="button" className="icon-button sm" onClick={() => void controller.shareStory()} aria-label={t("story.share")} title={t("story.share")}>
          <Share2 size={13} />
        </button>
      )}
      <button type="button" className="icon-button sm" onClick={closeAll} aria-label={t("common.close")} title={t("common.close")}>
        <X size={14} />
      </button>
    </div>
  );

  if (!story) {
    return (
      <>
        {header}
        <div className="panel-scroll scroll-thin">
          {detailLoading ? (
            <DetailSkeleton />
          ) : (
            <div className="error-banner" role="alert">
              <TriangleAlert size={15} style={{ flexShrink: 0, marginTop: 1 }} aria-hidden="true" />
              <div className="grow">
                <div className="err-title">{t("errors.storyLoad")}</div>
                <div>{detailError || t("errors.generic")}</div>
                {selectedStoryId && (
                  <div style={{ marginTop: 8 }}>
                    <button type="button" className="small-btn primary" onClick={() => void controller.openStory(selectedStoryId)}>
                      <RefreshCw size={12} aria-hidden="true" /> {t("common.retry")}
                    </button>
                  </div>
                )}
              </div>
            </div>
          )}
        </div>
      </>
    );
  }

  const color = categoryColor(story.category);
  const loc: StoryLocation | null = story.location;
  const ai = story.ai_summary;
  const method = ai?.method || story.summary_method || "extractive";
  const methodKey = `story.method.${method}`;
  const methodLabel = t(methodKey, { model: ai?.model || "" }) === methodKey ? method : t(methodKey, { model: ai?.model || "" });
  const neutral = ai?.neutral_summary || (!ai ? story.summary : null);
  const reportedFacts = ai?.reported_facts || [];
  const inferred = ai?.inferred_context || [];
  const showOriginal = isDifferentTitle(story.title, story.original_title);
  const verifyKey = `verify.${story.verification_status}`;
  const verifyLabel = t(verifyKey) === verifyKey ? story.verification_status : t(verifyKey);
  const latest = story.updated_at || story.latest_published_at || story.published_at;
  const countryName = loc?.country_code
    ? localizedCountryName(
        countries.find((c) => c.code === loc.country_code),
        locale,
        loc.country_code,
      )
    : null;
  const basisText = story.location_basis || loc?.reference_note || "";
  const articles = sources?.articles || [];
  const independent = sources?.independent_sources || story.independent_sources || [];
  const limitations = sources?.verification_limitations || story.verification_limitations || [];
  const breakdown = story.importance_breakdown && Object.keys(story.importance_breakdown).length ? story.importance_breakdown : null;
  const precisionKey = loc ? `precision.${loc.precision}` : "precision.none";
  const precisionLabel = t(precisionKey) === precisionKey ? loc?.precision || "" : t(precisionKey);
  const confidencePct = loc ? Math.max(0, Math.min(100, Math.round((loc.confidence || 0) * 100))) : 0;

  const tabBtn = (tab: DetailTab, label: string, icon: ReactNode) => (
    <button
      type="button"
      role="tab"
      aria-selected={detailTab === tab}
      className={detailTab === tab ? "active" : ""}
      onClick={() => setDetailTab(tab)}
      data-testid={`detail-tab-${tab}`}
    >
      {icon} {label}
    </button>
  );

  return (
    <>
      {header}
      <div className="panel-scroll scroll-thin" data-testid="story-detail">
        <div className="detail-body">
          {/* Kicker */}
          <div className="detail-kicker">
            <span className="story-cat">
              <span className="chip-dot" style={{ background: color }} aria-hidden="true" />
              {categoryDisplayName(story.category, story.category_name || story.category, locale)}
            </span>
            <span className={cx("verify-dot", story.verification_status)}>{verifyLabel}</span>
            {story.source_count > 1 && (
              <span className="meta-tag green">
                {story.source_count} {t("common.sources")}
              </span>
            )}
            {story.is_demo && <span className="meta-tag amber">{t("panel.demo")}</span>}
            {detailLoading && <span className="spinner" aria-label={t("common.loading")} style={{ marginInlineStart: "auto" }} />}
          </div>

          <h1 className="detail-title" dir="auto" data-testid="detail-title">
            {story.title}
          </h1>
          {showOriginal && (
            <p className="detail-original" dir="auto" lang={story.language || undefined}>
              {story.original_title}
            </p>
          )}

          <div className="detail-byline">
            <span className="src-name">{story.source_name}</span>
            <span>·</span>
            <span>{formatDate(story.published_at, tz, locale, "long")}</span>
            <span>·</span>
            <span>{formatRelative(latest, now, locale)}</span>
            <span className="mono" style={{ fontSize: 10, color: "var(--faint)" }}>
              {story.language?.toUpperCase()}
            </span>
          </div>

          {/* Actions */}
          <div className="detail-actions">
            <a
              className="action-primary"
              href={safeUrl(story.source_url)}
              target="_blank"
              rel="noopener noreferrer"
              title={t("story.openArticleHint")}
              data-testid="read-original"
            >
              {t("story.readOriginal")} <ArrowUpRight size={14} aria-hidden="true" />
            </a>
            {loc && (
              <button type="button" className="action-ghost" onClick={openOnMap} title={t("story.openOnMap")}>
                <MapPin size={13} aria-hidden="true" />
                {t("story.openOnMap")}
              </button>
            )}
            <button type="button" className="action-ghost" onClick={() => void controller.shareStory()} title={t("story.share")} aria-label={t("story.share")}>
              <Share2 size={13} aria-hidden="true" />
            </button>
          </div>

          {/* Tabs */}
          <div className="detail-tabs" role="tablist" aria-label={t("story.report")}>
            {tabBtn("report", t("story.report"), <FileText size={12} aria-hidden="true" />)}
            {tabBtn("evidence", t("story.evidence"), <Link2 size={12} aria-hidden="true" />)}
            {tabBtn("ranking", t("story.ranking"), <BarChart3 size={12} aria-hidden="true" />)}
          </div>

          {/* ── REPORT TAB ─────────────────────────────────────────────── */}
          {detailTab === "report" && (
            <div role="tabpanel">
              <div className="block cyan">
                <div className="block-label">
                  <span>{t("story.synthesis")}</span>
                  <span className="mono" style={{ marginInlineStart: "auto", letterSpacing: 0, textTransform: "none", color: "var(--faint)" }}>
                    {methodLabel}
                  </span>
                </div>
                {neutral ? (
                  <p className="summary-text" dir="auto" data-testid="detail-summary">
                    {neutral}
                  </p>
                ) : (
                  <p className="summary-text" style={{ color: "var(--muted)" }}>
                    {t("story.noExcerpt")}
                  </p>
                )}
                {reportedFacts.length > 0 && (
                  <>
                    <div className="sub-label">{t("story.reportedFacts")}</div>
                    <ul className="fact-list">
                      {reportedFacts.map((f, i) => (
                        <li key={i} className="fact-item" dir="auto">
                          {f}
                        </li>
                      ))}
                    </ul>
                  </>
                )}
                {ai?.disclaimer && <p className="disclaimer-note">{ai.disclaimer}</p>}
              </div>

              {inferred.length > 0 && (
                <div className="block amber">
                  <div className="block-label">
                    <TriangleAlert size={11} aria-hidden="true" />
                    {ai?.labels?.inferred_context || t("story.platformAnalysis")}
                  </div>
                  <ul className="fact-list">
                    {inferred.map((f, i) => (
                      <li key={i} className="fact-item" dir="auto">
                        {f}
                      </li>
                    ))}
                  </ul>
                </div>
              )}

              {/* Metadata */}
              <div className="meta-grid">
                <div className="meta-cell">
                  <div className="k">{t("story.published")}</div>
                  <div className="v">{formatDate(story.published_at, tz, locale, "medium")}</div>
                </div>
                <div className="meta-cell">
                  <div className="k">{t("story.updated")}</div>
                  <div className="v">{formatDate(latest, tz, locale, "medium")}</div>
                </div>
                <div className="meta-cell">
                  <div className="k">{t("story.eventDate")}</div>
                  <div className="v">{story.event_at ? formatDate(story.event_at, tz, locale, "medium") : t("story.notEstablished")}</div>
                </div>
                <div className="meta-cell">
                  <div className="k">{t("story.retrieved")}</div>
                  <div className="v">{formatDate(story.retrieved_at, tz, locale, "medium")}</div>
                </div>
                <div className="meta-cell">
                  <div className="k">{t("story.precision")}</div>
                  <div className="v">{precisionLabel}</div>
                </div>
                <div className="meta-cell">
                  <div className="k">{t("story.sourceLabel")}</div>
                  <div className="v">{story.source_name}</div>
                </div>
              </div>

              {/* Location card */}
              {loc ? (
                <div className="loc-card" data-testid="location-card">
                  <MiniMap latitude={loc.latitude} longitude={loc.longitude} precision={loc.precision} color={color} label={loc.name} />
                  <div className="loc-card-body">
                    <div className="loc-name-row">
                      <span className="loc-pin-badge" aria-hidden="true">
                        <MapPin size={15} />
                      </span>
                      <div style={{ minWidth: 0 }}>
                        <div className="loc-name">{loc.name}</div>
                        <div className="loc-admin">
                          {[loc.admin1, countryName].filter(Boolean).join(", ") || loc.country_code}
                        </div>
                      </div>
                    </div>
                    <div className="loc-facts">
                      <div className="loc-fact">
                        <div className="k">{t("story.precision")}</div>
                        <div className="v">{precisionLabel}</div>
                      </div>
                      <div className="loc-fact">
                        <div className="k">{t("story.coordinates")}</div>
                        <div className="v mono" style={{ fontSize: 10.5 }}>
                          {formatCoord(loc.latitude, loc.longitude)}
                        </div>
                      </div>
                      <div className="loc-fact">
                        <div className="k">{t("story.confidence")}</div>
                        <div className="v mono">
                          {confidencePct}%
                          <div className="conf-bar" role="presentation">
                            <div className="conf-fill" style={{ width: `${confidencePct}%` }} />
                          </div>
                        </div>
                      </div>
                      <div className="loc-fact">
                        <div className="k">{t("story.locationSource")}</div>
                        <div className="v">{loc.source || loc.evidence?.rule || "gazetteer"}</div>
                      </div>
                    </div>
                    <p className="basis-note">
                      <b>{t("story.whyLocation")}</b>{" "}
                      {basisText ||
                        (loc.evidence?.context
                          ? `${loc.evidence.context}`
                          : `${loc.name} was resolved from the retrieved headline or excerpt.`)}
                    </p>
                  </div>
                </div>
              ) : (
                <div className="unlocated-card" data-testid="unlocated-card">
                  <TriangleAlert size={16} className="ic" aria-hidden="true" />
                  <div>
                    <h5>{t("story.unlocatedTitle")}</h5>
                    <p>{t("story.unlocatedBody")}</p>
                  </div>
                </div>
              )}

              {/* Related coverage */}
              {related.length > 0 && (
                <div className="block">
                  <div className="block-label">
                    <span>{t("story.related")}</span>
                    <span className="mono" style={{ marginInlineStart: "auto", letterSpacing: 0, textTransform: "none" }}>
                      {related.length}
                    </span>
                  </div>
                  {related.map((rel) => (
                    <button key={rel.id} type="button" className="related-card" onClick={() => void controller.openStory(rel)}>
                      <div style={{ minWidth: 0, flex: 1, textAlign: "start" }}>
                        <div className="rc-title" dir="auto">
                          {rel.title}
                        </div>
                        <div className="rc-meta">
                          {rel.source_name} · {formatRelative(rel.published_at, now, locale)}
                          {rel.location ? ` · ${rel.location.name}` : ""}
                        </div>
                      </div>
                      <ArrowUpRight size={13} style={{ color: "var(--faint)", flexShrink: 0, marginTop: 2 }} aria-hidden="true" />
                    </button>
                  ))}
                </div>
              )}
              {related.length === 0 && detail && (
                <p className="disclaimer-note" style={{ marginBottom: 12 }}>
                  {t("story.relatedEmpty")}
                </p>
              )}

              <StoryTimelineBlock story={story} />
            </div>
          )}

          {/* ── EVIDENCE TAB ───────────────────────────────────────────── */}
          {detailTab === "evidence" && (
            <div role="tabpanel">
              <div className="block">
                <div className="block-label">
                  <span>{t("story.evidenceTitle")}</span>
                  {sources && (
                    <span className="mono" style={{ marginInlineStart: "auto", letterSpacing: 0, textTransform: "none", color: "var(--muted)" }}>
                      {t("story.articlesRetrieved", { count: sources.total_articles })}
                    </span>
                  )}
                </div>
                {articles.length === 0 && detailLoading && (
                  <div className="loading-copy" style={{ padding: 0 }}>
                    <span className="spinner" aria-hidden="true" /> {t("common.loading")}
                  </div>
                )}
                {articles.map((a, i) => (
                  <div key={a.id} className="source-item">
                    <span className="num">{i + 1}</span>
                    <div className="grow">
                      <div className="s-name">
                        <span>{a.source_name}</span>
                        {a.is_primary && <span className="meta-tag cyan">{t("story.primary")}</span>}
                        {a.provider && <span className="meta-tag">{a.provider}</span>}
                      </div>
                      <div className="s-title" dir="auto">
                        {a.title}
                      </div>
                      <div className="s-meta">
                        <span>{a.published_at ? formatDate(a.published_at, tz, locale, "medium") : t("story.publishedMissing")}</span>
                        <span>{a.source_domain}</span>
                        {a.language && <span>{a.language.toUpperCase()}</span>}
                      </div>
                    </div>
                    <a
                      className="s-open"
                      href={safeUrl(a.source_url)}
                      target="_blank"
                      rel="noopener noreferrer"
                      aria-label={t("story.openSource")}
                      title={t("story.openSource")}
                    >
                      <ExternalLink size={14} />
                    </a>
                  </div>
                ))}
              </div>

              <div className="block">
                <div className="block-label">
                  <span>{t("story.reportedSources")}</span>
                  <span className="mono" style={{ marginInlineStart: "auto", letterSpacing: 0, textTransform: "none", color: "var(--muted)" }}>
                    {t("story.independentCount", { count: sources?.independent_source_count ?? independent.length })}
                  </span>
                </div>
                {independent.map((s, i) => (
                  <div key={`${s.domain}-${i}`} className="source-item">
                    <span className="num">{i + 1}</span>
                    <div className="grow">
                      <div className="s-name">
                        <span>{s.name}</span>
                        {s.official && <span className="meta-tag green">{t("story.official")}</span>}
                        {s.state_affiliated && <span className="meta-tag amber">{t("story.stateAffiliated")}</span>}
                        {s.tier && <span className="meta-tag">{t("story.sourceTier", { tier: s.tier })}</span>}
                      </div>
                      {s.title && (
                        <div className="s-title" dir="auto">
                          {s.title}
                        </div>
                      )}
                      <div className="s-meta">
                        <span>{s.domain}</span>
                        {s.published_at && <span>{formatDate(s.published_at, tz, locale, "medium")}</span>}
                        {s.language && <span>{s.language.toUpperCase()}</span>}
                      </div>
                    </div>
                    {s.url && (
                      <a
                        className="s-open"
                        href={safeUrl(s.url)}
                        target="_blank"
                        rel="noopener noreferrer"
                        aria-label={t("story.openSource")}
                        title={t("story.openSource")}
                      >
                        <ExternalLink size={14} />
                      </a>
                    )}
                  </div>
                ))}
                {independent.length === 0 && <div className="unlocated-hint">{t("story.relatedEmpty")}</div>}
              </div>

              {limitations.length > 0 && (
                <div className="block amber">
                  <div className="block-label">
                    <TriangleAlert size={11} aria-hidden="true" /> {t("story.limitations")}
                  </div>
                  <ul className="limits-list">
                    {limitations.map((l, i) => (
                      <li key={i}>{l}</li>
                    ))}
                  </ul>
                </div>
              )}

              <p className="disclaimer-note">
                <b style={{ color: "var(--muted)" }}>{t("story.attributionNote")}: </b>
                {sources?.attribution_note ||
                  "Each article is attributed to its original publisher. ATLAS PULSE clusters reports about the same event but does not claim they are independent verification unless they come from distinct publisher domains."}
              </p>
            </div>
          )}

          {/* ── RANKING TAB ────────────────────────────────────────────── */}
          {detailTab === "ranking" && (
            <div role="tabpanel">
              <div className="rank-hero">
                <div className="rank-number">
                  {Math.round(story.importance_score)}
                  <small>/100</small>
                </div>
                <div>
                  <div className="rh-label">{t("story.importance")}</div>
                  <div className="rh-desc">{t("story.rankingHint")}</div>
                </div>
              </div>

              {breakdown ? (
                <div className="block">
                  <div className="block-label">
                    <span>{t("story.rankingTitle")}</span>
                    <span className="mono" style={{ marginInlineStart: "auto", letterSpacing: 0, textTransform: "none" }}>
                      {t("story.rankingVersion", { version: breakdown.methodology_version || "1.0" })}
                    </span>
                  </div>
                  {RANK_ORDER.filter((k) => k in (breakdown.components || {})).map((key) => {
                    const raw = Number(breakdown.components[key] ?? 0);
                    const compPct = Math.max(0, Math.min(100, raw <= 1 ? raw * 100 : raw));
                    const weight = Number(breakdown.weights?.[key] ?? 0);
                    const weightedRaw = breakdown.weighted?.[key];
                    const weightedPts = weightedRaw !== undefined ? (Number(weightedRaw) <= 1 ? Number(weightedRaw) * 100 : Number(weightedRaw)) : (weight * compPct);
                    const label = t(RANK_LABEL_KEYS[key] || key);
                    return (
                      <div key={key} className="rank-row">
                        <div className="rank-row-head">
                          <span>{label}</span>
                          <span className="mono">
                            {t("story.rankingWeight", { weight: weight.toFixed(2) })} · {compPct.toFixed(0)} → +{weightedPts.toFixed(1)}
                          </span>
                        </div>
                        <div className="rank-track">
                          <div className="rank-fill" style={{ width: `${Math.max(2, compPct)}%` }} />
                        </div>
                      </div>
                    );
                  })}
                  <div className="rank-formula">
                    importance = 100 × Σ(weight × component)
                    <br />
                    {RANK_ORDER.filter((k) => k in (breakdown.weights || {}))
                      .map((k) => `${Number(breakdown.weights[k]).toFixed(2)}·${k}`)
                      .join(" + ")}{" "}
                    = {Number(story.importance_score).toFixed(1)}
                  </div>
                </div>
              ) : (
                !detailLoading && <div className="block">{t("story.rankingHint")}</div>
              )}

              <div className="block">
                <div className="block-label">
                  <Clock size={11} aria-hidden="true" /> {t("story.timeline")}
                </div>
                <div className="meta-grid" style={{ margin: 0, border: "none", padding: 0, background: "transparent" }}>
                  <div className="meta-cell">
                    <div className="k">{t("story.corroboration")}</div>
                    <div className="v">{story.source_count}</div>
                  </div>
                  <div className="meta-cell">
                    <div className="k">{t("story.updated")}</div>
                    <div className="v">{formatDate(latest, tz, locale, "medium")}</div>
                  </div>
                </div>
                {typeof breakdown?.notes?.scale === "string" && (
                  <p className="disclaimer-note" dir="auto">
                    {breakdown.notes.scale}
                  </p>
                )}
              </div>

              <p className="disclaimer-note">
                <TriangleAlert size={11} style={{ verticalAlign: "-1px", marginInlineEnd: 4 }} aria-hidden="true" />
                {t("story.rankingNotVerified")}
              </p>
            </div>
          )}
        </div>
      </div>
    </>
  );
}
