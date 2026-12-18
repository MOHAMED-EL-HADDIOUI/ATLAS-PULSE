"use client";

import { useEffect, useMemo, useState } from "react";
import { AnimatePresence, motion } from "framer-motion";
import {
  Clock,
  Globe,
  MapPin,
  Newspaper,
  RefreshCw,
  TriangleAlert,
  X,
} from "lucide-react";
import {
  bucketLabel,
  categoryColor,
  cx,
  formatDate,
  formatNumber,
  formatPercent,
  formatRelative,
  localizedCountryName,
  mapParsedRangeToUi,
  storyFallsInBucket,
  storyMatchesLocation,
  timezoneLabel,
} from "@/lib/format";
import { categoryDisplayName, regionDisplayName, translate } from "@/lib/i18n";
import type { LocationStat, Story, UiLocale } from "@/lib/types";
import { controller } from "@/store/controller";
import { useAtlas } from "@/store/useAtlas";
import StoryCard from "./StoryCard";
import StoryDetail from "./StoryDetail";
import Flag from "./Flag";

function useNow(intervalMs = 60000): number {
  const [now, setNow] = useState<number>(() => Date.now());
  useEffect(() => {
    const t = window.setInterval(() => setNow(Date.now()), intervalMs);
    return () => window.clearInterval(t);
  }, [intervalMs]);
  return now;
}

function LoadingStack() {
  return (
    <div className="loading-stack" aria-hidden="true">
      {[0, 1, 2].map((i) => (
        <div key={i} className="skeleton-card">
          <div style={{ display: "flex", gap: 8, justifyContent: "space-between" }}>
            <div className="skeleton" style={{ width: 86, height: 9 }} />
            <div className="skeleton" style={{ width: 44, height: 9 }} />
          </div>
          <div className="skeleton" style={{ width: "94%", height: 13 }} />
          <div className="skeleton" style={{ width: "72%", height: 13 }} />
          <div className="skeleton" style={{ width: "84%", height: 9 }} />
          <div style={{ display: "flex", gap: 8 }}>
            <div className="skeleton" style={{ width: 60, height: 9 }} />
            <div className="skeleton" style={{ width: 52, height: 9 }} />
          </div>
        </div>
      ))}
    </div>
  );
}

function Overview({ onCollapse }: { onCollapse?: () => void }) {
  const locale = useAtlas((s) => s.uiLocale);
  const result = useAtlas((s) => s.result);
  const searchStatus = useAtlas((s) => s.searchStatus);
  const searchError = useAtlas((s) => s.searchError);
  const parsedQuery = useAtlas((s) => s.parsedQuery);
  const partialStories = useAtlas((s) => s.partialStories);
  const partialUnlocated = useAtlas((s) => s.partialUnlocated);
  const countries = useAtlas((s) => s.countries);
  const regions = useAtlas((s) => s.regions);
  const selectedCountry = useAtlas((s) => s.selectedCountry);
  const selectedRegion = useAtlas((s) => s.selectedRegion);
  const selectedLocationId = useAtlas((s) => s.selectedLocationId);
  const selectedLocationName = useAtlas((s) => s.selectedLocationName);
  const timelineFilter = useAtlas((s) => s.timelineFilter);
  const liveRaw = useAtlas((s) => s.liveRaw);
  const now = useNow(30000);
  const [showUnlocated, setShowUnlocated] = useState(false);
  const t = (key: string, vars?: Record<string, string | number>) => translate(locale, key, vars);

  const searchId = result ? result.search_id : partialStories || partialUnlocated ? "partial" : "none";
  useEffect(() => {
    setShowUnlocated(false);
  }, [searchId, selectedLocationId]);

  const country = selectedCountry ? countries.find((c) => c.code === selectedCountry) || null : null;
  const regionInfo = selectedRegion ? regions.find((r) => r.key === selectedRegion) || null : null;
  const effectiveParsed = parsedQuery || result?.parsed_query || null;
  const tz = effectiveParsed?.timezone || country?.timezone || "UTC";
  const searching = searchStatus === "searching";
  const stats = result?.statistics || null;
  const timeline = result?.timeline || null;

  const allLocated = result ? result.stories : partialStories || [];
  const allUnlocated = result ? result.unlocated_stories : partialUnlocated || [];
  const isPartial = !result && searching;

  const points = timeline?.points || [];
  const activePoint = timelineFilter && points.length ? points[Math.min(Math.max(timelineFilter.index, 0), points.length - 1)] : null;
  const timelineText = activePoint
    ? t(timelineFilter?.mode === "upto" ? "panel.timelineCumulative" : "panel.timelineFilter", {
        label: bucketLabel(activePoint, tz, locale, timeline?.granularity || "1d"),
      })
    : "";

  const filteredLocated = useMemo(() => {
    let list = allLocated;
    if (selectedLocationId) list = list.filter((s) => storyMatchesLocation(s, selectedLocationId, selectedLocationName));
    if (timelineFilter && activePoint) {
      list = list.filter((s) => storyFallsInBucket(s, activePoint, timelineFilter.mode === "upto"));
    }
    return list;
  }, [allLocated, selectedLocationId, selectedLocationName, timelineFilter, activePoint]);

  const filteredUnlocated = useMemo(() => {
    if (selectedLocationId) return [];
    let list = allUnlocated;
    if (timelineFilter && activePoint) {
      list = list.filter((s) => storyFallsInBucket(s, activePoint, timelineFilter.mode === "upto"));
    }
    return list;
  }, [allUnlocated, selectedLocationId, timelineFilter, activePoint]);

  const eyebrow = country
    ? t("panel.countryBrief")
    : regionInfo || selectedRegion
      ? t("panel.regionalBrief")
      : t("panel.globalBrief");

  const regionName = selectedRegion ? regionDisplayName(selectedRegion, regionInfo?.name || selectedRegion, locale) : "";

  const onPickLocation = (loc: LocationStat) => {
    if (!loc.latitude || !loc.longitude) return;
    if (selectedCountry && loc.country_code === selectedCountry) {
      controller.selectLocationFilter({
        id: loc.location_id,
        name: loc.name,
        latitude: loc.latitude,
        longitude: loc.longitude,
        precision: loc.precision,
        country_code: loc.country_code,
      });
    } else {
      controller.flyToPlace({
        id: loc.location_id,
        name: loc.name,
        latitude: loc.latitude,
        longitude: loc.longitude,
        precision: loc.precision,
        country_code: loc.country_code,
      });
    }
  };

  const maxSpark = Math.max(1, ...points.map((p) => p.count));
  const maxCategory = Math.max(1, ...(stats?.top_categories || []).map((c) => c.count));
  const topShareRaw = stats?.source_diversity?.top_source_share ?? 0;
  const topShare = Math.round(topShareRaw <= 1 ? topShareRaw * 100 : topShareRaw);

  const hero = country || regionInfo || selectedRegion ? (
    <div className="country-hero">
      <div className="country-flag-lg" aria-hidden="true">
        {country ? <Flag code={country.code} emoji={country.flag} size={32} /> : <Globe size={24} style={{ color: "var(--cyan)" }} />}
      </div>
      <div style={{ minWidth: 0, flex: 1 }}>
        <h2 className="country-title">
          {country ? localizedCountryName(country, locale) : regionName}
        </h2>
        <div className="country-sub">
          {country ? (
            <>
              <span className="mono">{country.code}</span>
              {country.capital ? <span>· {country.capital}</span> : null}
              {country.timezone ? <span>· {timezoneLabel(country.timezone)}</span> : null}
              {country.macro_region ? (
                <span className="country-region-tag">{regionDisplayName(country.macro_region, country.macro_region, locale)}</span>
              ) : null}
            </>
          ) : (
            <>
              {regionInfo?.country_count ? (
                <span>
                  {regionInfo.country_count} {t("nav.countries").toLowerCase()}
                </span>
              ) : null}
              <span className="country-region-tag">{t("panel.regionalBrief")}</span>
            </>
          )}
        </div>
      </div>
    </div>
  ) : null;

  // ── Hard error (no data to show) ───────────────────────────────────────────
  if (searchStatus === "error" && !result) {
    return (
      <>
        <div className="panel-head">
          <span className="panel-eyebrow">{eyebrow}</span>
          <div className="right-head-actions">
            {onCollapse && (
              <button type="button" className="icon-button sm" onClick={onCollapse} aria-label={t("nav.collapse")} title={t("nav.collapse")}>
                <X size={14} />
              </button>
            )}
          </div>
        </div>
        <div className="panel-scroll scroll-thin">
          {hero}
          <div className="error-banner" role="alert">
            <TriangleAlert size={15} style={{ flexShrink: 0, marginTop: 1 }} aria-hidden="true" />
            <div className="grow">
              <div className="err-title">{t("search.failed")}</div>
              <div>{searchError || t("errors.generic")}</div>
              <div style={{ display: "flex", gap: 6, marginTop: 8, flexWrap: "wrap" }}>
                <button type="button" className="small-btn primary" onClick={() => void controller.retrySearch()}>
                  <RefreshCw size={12} aria-hidden="true" /> {t("search.retry")}
                </button>
                <button type="button" className="small-btn" onClick={() => void controller.goGlobal()}>
                  <Globe size={12} aria-hidden="true" /> {t("nav.reset")}
                </button>
              </div>
            </div>
          </div>
        </div>
      </>
    );
  }

  // ── Initial loading (no partial data yet) ──────────────────────────────────
  if (searching && !result && allLocated.length === 0 && allUnlocated.length === 0 && !partialStories && !partialUnlocated) {
    return (
      <>
        <div className="panel-head">
          <span className="panel-eyebrow">{eyebrow}</span>
          <div className="right-head-actions">
            <span className="spinner" aria-hidden="true" />
            {onCollapse && (
              <button type="button" className="icon-button sm" onClick={onCollapse} aria-label={t("nav.collapse")} title={t("nav.collapse")}>
                <X size={14} />
              </button>
            )}
          </div>
        </div>
        <div className="panel-scroll scroll-thin" aria-busy="true">
          {hero}
          <div className="loading-copy">
            <span className="spinner" aria-hidden="true" />
            <div>
              <div>{country || selectedRegion ? t("panel.loadingSearch") : t("panel.loadingGlobal")}</div>
              <small>{country || selectedRegion ? t("panel.loadingSearchHint") : t("panel.loadingGlobalHint")}</small>
            </div>
          </div>
          {liveRaw > 0 && (
            <div className="loading-copy" style={{ paddingTop: 2 }}>
              <span className="mono" style={{ fontSize: 10.5, color: "var(--cyan)" }}>
                {formatNumber(liveRaw, locale)} {t("panel.discovered").toLowerCase()}
              </span>
            </div>
          )}
          <LoadingStack />
        </div>
      </>
    );
  }

  // ── Cancelled ──────────────────────────────────────────────────────────────
  if (searchStatus === "cancelled" && !result) {
    return (
      <>
        <div className="panel-head">
          <span className="panel-eyebrow">{eyebrow}</span>
          <div className="right-head-actions">
            {onCollapse && (
              <button type="button" className="icon-button sm" onClick={onCollapse} aria-label={t("nav.collapse")} title={t("nav.collapse")}>
                <X size={14} />
              </button>
            )}
          </div>
        </div>
        <div className="panel-scroll scroll-thin">
          {hero}
          <div className="empty-state">
            <div className="empty-icon">
              <Clock size={19} />
            </div>
            <h4>{t("search.cancelled")}</h4>
            <p>{searchError || t("panel.noStoriesHint")}</p>
            <div style={{ marginTop: 12, display: "flex", gap: 6, justifyContent: "center" }}>
              <button type="button" className="small-btn primary" onClick={() => void controller.retrySearch()}>
                <RefreshCw size={12} aria-hidden="true" /> {t("search.retry")}
              </button>
            </div>
          </div>
        </div>
      </>
    );
  }

  const providersOk = result ? result.providers.filter((p) => p.ok).length : 0;
  const providersTotal = result ? result.providers.length : 0;
  const brief = result?.brief || null;
  const synthesisIsAI = brief?.ai_used_for_story_summaries || brief?.method === "llm";

  return (
    <>
      <div className="panel-head">
        <span className="panel-eyebrow">{eyebrow}</span>
        <div className="right-head-actions">
          <button
            type="button"
            className="icon-button sm"
            onClick={() => void controller.retrySearch()}
            aria-label={t("search.retry")}
            title={t("search.retry")}
          >
            <RefreshCw size={13} />
          </button>
          {onCollapse && (
            <button type="button" className="icon-button sm" onClick={onCollapse} aria-label={t("nav.collapse")} title={t("nav.collapse")}>
              <X size={14} />
            </button>
          )}
        </div>
      </div>

      <div className="panel-scroll scroll-thin" data-testid="overview-scroll">
        {hero}

        {isPartial && (
          <div className="loading-copy" style={{ paddingTop: 8 }}>
            <span className="spinner" aria-hidden="true" />
            <div>
              <div>{t("panel.loadingSearch")}</div>
              <small>{t("panel.loadingSearchHint")}</small>
            </div>
          </div>
        )}

        {brief && result && (
          <div className="brief-block">
            <div className="dash-title" style={{ marginBottom: 0 }}>
              <span>{eyebrow}</span>
              <span className="mono" style={{ textTransform: "none", letterSpacing: 0 }}>
                {formatDate(result.generated_at, tz, locale, "short")}
              </span>
            </div>
            <p className="brief-text" dir="auto">
              {brief.text}
            </p>
            <div className="brief-meta">
              {result.is_demo ? (
                <span className="meta-tag amber">{t("panel.demo")}</span>
              ) : (
                <span className={cx("meta-tag", synthesisIsAI ? "violet" : "cyan")}>
                  {synthesisIsAI ? t("panel.briefMethodAI") : t("panel.briefMethod")}
                </span>
              )}
              {result.cached && <span className="meta-tag">{t("panel.cached")}</span>}
              <span className="meta-tag">
                {t("panel.providers", { ok: providersOk, total: providersTotal })}
              </span>
              {result.parsed_query.date_range && (
                <span className="meta-tag">{t(`range.${mapParsedRangeToUi(result.parsed_query.date_range)}`)}</span>
              )}
            </div>
            {points.length > 0 && (
              <div className="brief-spark" aria-hidden="true">
                {points.slice(-36).map((p, i) => (
                  <span
                    key={`${p.start}-${i}`}
                    className={p.count === 0 ? "zero" : undefined}
                    style={{ height: `${Math.max(4, Math.round((p.count / maxSpark) * 100))}%` }}
                    title={`${p.count}`}
                  />
                ))}
              </div>
            )}
            {result.is_demo && (
              <div className="unlocated-hint" style={{ color: "#ffd09e", padding: "8px 0 0" }}>
                {t("panel.demoBanner")}
              </div>
            )}
          </div>
        )}

        {stats && (
          <>
            <div className="metric-grid">
              <div className="metric-tile">
                <div className="metric-value">{formatNumber(stats.raw_articles, locale)}</div>
                <div className="metric-label">{t("panel.discovered")}</div>
                {stats.latest_update && <div className="metric-sub">{formatDate(stats.latest_update, tz, locale, "short")}</div>}
              </div>
              <div className="metric-tile">
                <div className="metric-value">{formatNumber(stats.total_stories, locale)}</div>
                <div className="metric-label">{t("panel.distinctStories")}</div>
                <div className="metric-sub">
                  {formatPercent(stats.located_percentage)} · {t("story.located")}
                </div>
              </div>
              <div className="metric-tile">
                <div className="metric-value">{formatNumber(stats.located_stories, locale)}</div>
                <div className="metric-label">{t("panel.locatedStories")}</div>
                <div className="metric-sub">
                  {stats.city_precision_stories} {t("precision.city")}
                </div>
              </div>
              <div className="metric-tile">
                <div className="metric-value">{formatNumber(stats.source_diversity?.distinct_domains ?? stats.source_count, locale)}</div>
                <div className="metric-label">{t("panel.sources")}</div>
                <div className="metric-sub">{t("panel.sourceShare", { share: topShare })}</div>
              </div>
            </div>

            {stats.top_categories.length > 0 && (
              <div className="dash-section">
                <div className="dash-title">
                  <span>{t("panel.topCategories")}</span>
                  <span className="mono" style={{ letterSpacing: 0 }}>{stats.top_categories.length}</span>
                </div>
                {stats.top_categories.slice(0, 5).map((c) => (
                  <div key={c.key} className="cat-bar-row">
                    <span className="cat-name">{categoryDisplayName(c.key, c.name, locale)}</span>
                    <span className="cat-bar-track">
                      <span
                        className="cat-bar-fill"
                        style={{ width: `${Math.max(4, Math.round((c.count / maxCategory) * 100))}%`, background: categoryColor(c.key) }}
                      />
                    </span>
                    <span className="cat-bar-count">{c.count}</span>
                  </div>
                ))}
              </div>
            )}

            {stats.top_locations.length > 0 && (
              <div className="dash-section">
                <div className="dash-title">
                  <span>{t("panel.topLocations")}</span>
                  <span className="mono" style={{ letterSpacing: 0 }}>{stats.top_locations.length}</span>
                </div>
                <div className="loc-chip-row">
                  {selectedCountry && selectedLocationId && (
                    <button
                      type="button"
                      className="loc-chip"
                      onClick={() => void controller.clearLocationFilter()}
                      title={t("panel.allStories")}
                    >
                      <Globe size={11} aria-hidden="true" />
                      {t("nav.all")}
                    </button>
                  )}
                  {stats.top_locations.slice(0, 12).map((loc) => {
                    const active = selectedLocationId === loc.location_id;
                    return (
                      <button
                        key={loc.location_id}
                        type="button"
                        className={active ? "loc-chip active" : "loc-chip"}
                        onClick={() => onPickLocation(loc)}
                        title={t("panel.filterByPlace", { name: loc.name })}
                        disabled={!loc.latitude || !loc.longitude}
                      >
                        <MapPin size={11} aria-hidden="true" />
                        <span style={{ overflow: "hidden", textOverflow: "ellipsis" }}>{loc.name}</span>
                        <span className="loc-count">{loc.story_count}</span>
                      </button>
                    );
                  })}
                </div>
              </div>
            )}

            {stats.sources.length > 0 && (
              <div className="dash-section">
                <div className="dash-title">
                  <span>{t("panel.sourceDiversity")}</span>
                  <span className="mono" style={{ letterSpacing: 0 }}>{stats.sources.length}</span>
                </div>
                <div className="source-pills">
                  {stats.sources.slice(0, 7).map((s) => (
                    <span key={s.domain || s.name} className="source-pill">
                      <b>{s.name}</b> {s.story_count}
                    </span>
                  ))}
                </div>
                <div className="source-line" style={{ marginTop: 8 }}>
                  {t("panel.distinctDomains", { count: stats.source_diversity?.distinct_domains ?? stats.source_count })}
                </div>
              </div>
            )}

            {stats.located_stories > 0 && stats.precision_distribution.length > 0 && (
              <div className="dash-section">
                <div className="dash-title">
                  <span>{t("panel.geoDistribution")}</span>
                </div>
                {stats.precision_distribution
                  .filter((p) => p.count > 0)
                  .map((p) => {
                    const labelKey = `precision.${p.precision}`;
                    const label = t(labelKey) === labelKey ? p.label : t(labelKey);
                    const share = Math.round((p.count / Math.max(1, stats.total_stories)) * 100);
                    const colors: Record<string, string> = {
                      venue: "#5ED6A0",
                      district: "#5ED6A0",
                      city: "#43D9FF",
                      region: "#5088FF",
                      country: "#94A3B8",
                    };
                    return (
                      <div key={p.precision} className="cat-bar-row">
                        <span className="cat-name">{label}</span>
                        <span className="cat-bar-track">
                          <span
                            className="cat-bar-fill"
                            style={{ width: `${Math.max(3, share)}%`, background: colors[p.precision] || "#94a3b8" }}
                          />
                        </span>
                        <span className="cat-bar-count">{p.count}</span>
                      </div>
                    );
                  })}
                <div className="source-pills" style={{ marginTop: 8 }}>
                  <span className="source-pill">
                    <span className="verify-dot corroborated">{t("verify.corroborated")}</span>{" "}
                    <b>{stats.verification?.corroborated_stories ?? stats.corroborated_stories}</b>
                  </span>
                  <span className="source-pill">
                    <span className="verify-dot official_source">{t("verify.official_source")}</span>{" "}
                    <b>{stats.verification?.official_source_stories ?? 0}</b>
                  </span>
                  <span className="source-pill">
                    <span className="verify-dot unverified">{t("verify.unverified")}</span>{" "}
                    <b>{stats.verification?.unverified_stories ?? stats.single_source_stories}</b>
                  </span>
                </div>
              </div>
            )}
          </>
        )}

        {(selectedLocationId || timelineFilter) && (
          <div style={{ padding: "6px 12px 0", display: "flex", flexDirection: "column", gap: 6 }}>
            {selectedLocationId && selectedLocationName && (
              <div className="location-banner" style={{ margin: 0 }}>
                <MapPin size={12} style={{ flexShrink: 0 }} aria-hidden="true" />
                <span className="grow">{selectedLocationName}</span>
                <button type="button" onClick={() => void controller.clearLocationFilter()}>
                  {selectedCountry ? t("panel.seeAll", { name: localizedCountryName(country, locale) }) : t("panel.clearFilter")}{" "}
                  <X size={11} aria-hidden="true" />
                </button>
              </div>
            )}
            {timelineFilter && activePoint && (
              <div className="location-banner" style={{ margin: 0 }}>
                <Clock size={12} style={{ flexShrink: 0 }} aria-hidden="true" />
                <span className="grow">{timelineText}</span>
                <button type="button" onClick={() => controller.setTimelineFilter(null)}>
                  {t("panel.clearFilter")} <X size={11} aria-hidden="true" />
                </button>
              </div>
            )}
          </div>
        )}

        <div className="feed-head">
          <span className="feed-head-title">{t("panel.latestReporting")}</span>
          <span className="feed-count">
            {filteredLocated.length} {filteredLocated.length === 1 ? t("common.story") : t("common.stories")}
          </span>
        </div>

        <div className="feed-list" data-testid="feed-list">
          {filteredLocated.map((story, i) => (
            <StoryCard key={story.id} story={story} index={i} now={now} locale={locale} />
          ))}

          {filteredLocated.length === 0 && (
            <div className="empty-state">
              <div className="empty-icon">
                <Newspaper size={19} />
              </div>
              <h4>{t("panel.noStories")}</h4>
              <p>{t("panel.noStoriesHint")}</p>
            </div>
          )}

          {filteredUnlocated.length > 0 && (
            <div className="unlocated-section">
              <button
                type="button"
                className="unlocated-toggle"
                onClick={() => setShowUnlocated((v) => !v)}
                aria-expanded={showUnlocated}
              >
                <span>
                  {showUnlocated
                    ? t("panel.lessUnlocated")
                    : t("panel.moreUnlocated", { count: filteredUnlocated.length })}
                </span>
                <span className="mono" style={{ fontSize: 10.5, color: "var(--amber)" }}>
                  {filteredUnlocated.length}
                </span>
              </button>
              <AnimatePresence initial={false}>
                {showUnlocated && (
                  <motion.div
                    initial={{ height: 0, opacity: 0 }}
                    animate={{ height: "auto", opacity: 1 }}
                    exit={{ height: 0, opacity: 0 }}
                    transition={{ duration: 0.22, ease: [0.22, 1, 0.36, 1] }}
                    style={{ overflow: "hidden" }}
                  >
                    <div className="unlocated-hint">{t("panel.unlocatedHint")}</div>
                    <div style={{ display: "flex", flexDirection: "column", gap: 6 }}>
                      {filteredUnlocated.map((story, i) => (
                        <StoryCard key={story.id} story={story} index={i} now={now} locale={locale} showLocation={false} />
                      ))}
                    </div>
                  </motion.div>
                )}
              </AnimatePresence>
            </div>
          )}
        </div>

        {result && (
          <div className="source-line" style={{ padding: "0 16px 18px", flexDirection: "column", alignItems: "flex-start", gap: 4 }}>
            <span>{result.disclaimer}</span>
            <span>
              {t("story.retrieved")}: {formatDate(result.generated_at, tz, locale, "short")} · {Math.round(result.duration_ms)} ms
            </span>
          </div>
        )}
      </div>
    </>
  );
}

export function SideContent({ onCollapse, mobile = false }: { onCollapse?: () => void; mobile?: boolean }) {
  const selectedStoryId = useAtlas((s) => s.selectedStoryId);
  const selectedStory = useAtlas((s) => s.selectedStory);
  const detail = useAtlas((s) => s.detail);
  const detailLoading = useAtlas((s) => s.detailLoading);
  if (selectedStoryId && (selectedStory || detail || detailLoading)) {
    return <StoryDetail mobile={mobile} />;
  }
  return <Overview onCollapse={onCollapse} />;
}

export default function RightPanel() {
  const open = useAtlas((s) => s.rightOpen);
  const toggleRight = useAtlas((s) => s.toggleRight);
  return (
    <aside className={open ? "panel-right glass" : "panel-right glass closed"} aria-label="Intelligence brief" data-testid="right-panel">
      <SideContent onCollapse={toggleRight} />
    </aside>
  );
}

// Re-exported helpers for other modules that want consistent relative time ticks.
export { useNow, formatRelative };
