"use client";

import { useMemo, useState } from "react";
import { ChevronDown, ChevronUp, Database, Globe, Minus, Search, X } from "lucide-react";
import { CATEGORY_COLORS, CATEGORY_KEYS, MACRO_REGIONS, POPULAR_COUNTRIES, TIME_RANGES } from "@/lib/constants";
import { categoryDisplayName, regionDisplayName, translate } from "@/lib/i18n";
import { localizedCountryName } from "@/lib/format";
import { controller } from "@/store/controller";
import { useAtlas } from "@/store/useAtlas";
import Flag from "./Flag";

export default function LeftPanel() {
  const locale = useAtlas((s) => s.uiLocale);
  const open = useAtlas((s) => s.leftOpen);
  const toggleLeft = useAtlas((s) => s.toggleLeft);
  const openModal = useAtlas((s) => s.openModal);
  const regions = useAtlas((s) => s.regions);
  const countries = useAtlas((s) => s.countries);
  const selectedCountry = useAtlas((s) => s.selectedCountry);
  const selectedRegion = useAtlas((s) => s.selectedRegion);
  const selectedCategory = useAtlas((s) => s.selectedCategory);
  const timeRange = useAtlas((s) => s.timeRange);
  const graticule = useAtlas((s) => s.graticule);
  const labels = useAtlas((s) => s.labels);
  const autoRotate = useAtlas((s) => s.autoRotate);
  const projection = useAtlas((s) => s.projection);
  const health = useAtlas((s) => s.health);
  const providers = useAtlas((s) => s.providers);
  const [countryQuery, setCountryQuery] = useState("");
  const [browseAll, setBrowseAll] = useState(false);
  const t = (key: string, vars?: Record<string, string | number>) => translate(locale, key, vars);
  const closeDrawerIfMobile = () => {
    if (typeof window !== "undefined" && window.innerWidth < 1024) useAtlas.setState({ leftOpen: false });
  };

  const regionList = regions.length
    ? regions
    : MACRO_REGIONS.map((r) => ({ key: r.key, name: r.name, center: r.center, zoom: r.zoom, country_count: 0, story_count: 0 }));

  const effectiveRegion = selectedRegion || (selectedCountry ? countries.find((c) => c.code === selectedCountry)?.macro_region || null : null);

  const sortedCountries = useMemo(() => {
    return [...countries].sort((a, b) => localizedCountryName(a, locale).localeCompare(localizedCountryName(b, locale), locale === "ar" ? "ar" : locale === "fr" ? "fr" : "en"));
  }, [countries, locale]);

  const shownCountries = useMemo(() => {
    const q = countryQuery.trim().toLowerCase();
    if (!q) return browseAll ? sortedCountries : [];
    const norm = (s: string) => s.toLowerCase().normalize("NFKD").replace(/[\u0300-\u036f]/g, "");
    const nq = norm(q);
    return sortedCountries.filter((c) => {
      if (c.code.toLowerCase() === nq || (c.code === "GB" && nq === "uk")) return true;
      const names = [c.name, c.official_name || "", c.capital || "", ...Object.values(c.translations || {})];
      return names.some((n) => n && norm(n).includes(nq));
    });
  }, [browseAll, countryQuery, sortedCountries]);

  const quick = useMemo(
    () => POPULAR_COUNTRIES.map((code) => countries.find((c) => c.code === code)).filter(Boolean),
    [countries],
  );

  const activeRangeHint = TIME_RANGES.find((r) => r.key === timeRange)?.hintKey || "";
  const providerList = providers?.providers || [];
  const enabledProviders = providerList.filter((p) => p.enabled).length;
  const okProviders = providerList.filter((p) => p.enabled && p.stats.last_success_at).length;

  return (
    <aside className={open ? "panel-left glass" : "panel-left glass closed"} aria-label={t("nav.filters")} data-testid="left-panel">
      <div className="panel-head">
        <span className="panel-eyebrow">{t("nav.filters")}</span>
        <button type="button" className="icon-button sm" onClick={toggleLeft} aria-label={t("nav.collapse")} title={t("nav.collapse")}>
          <X size={14} />
        </button>
      </div>

      <div className="panel-scroll scroll-thin">
        <section className="section">
          <div className="section-label">
            <span>{t("nav.theaters")}</span>
          </div>
          <div className="region-list" role="navigation" aria-label={t("nav.theaters")}>
            {regionList.map((r) => {
              const isGlobal = r.key === "global";
              const active = isGlobal ? !selectedCountry && !selectedRegion : effectiveRegion === r.key;
              const name = regionDisplayName(r.key, r.name, locale);
              return (
                <button
                  key={r.key}
                  type="button"
                  className={active ? "region-row active" : "region-row"}
                  onClick={() => {
                    if (isGlobal) void controller.goGlobal();
                    else void controller.selectRegion(r.key);
                    closeDrawerIfMobile();
                  }}
                  aria-current={active ? "true" : undefined}
                >
                  <Globe size={13} style={{ opacity: isGlobal ? 0.9 : 0.65, flexShrink: 0 }} aria-hidden="true" />
                  <span>{name}</span>
                  <span className="region-count">{r.story_count || 0}</span>
                </button>
              );
            })}
          </div>
        </section>

        <section className="section">
          <div className="section-label">
            <span>{t("nav.filters")}</span>
          </div>
          <div className="chips">
            <button
              type="button"
              className={!selectedCategory ? "chip active" : "chip"}
              onClick={() => void controller.selectCategory(null)}
              aria-pressed={!selectedCategory}
            >
              {t("cat.all")}
            </button>
            {CATEGORY_KEYS.map((key) => {
              const active = selectedCategory === key;
              return (
                <button
                  key={key}
                  type="button"
                  className={active ? "chip active" : "chip"}
                  onClick={() => {
                    void controller.selectCategory(active ? null : key);
                    closeDrawerIfMobile();
                  }}
                  aria-pressed={active}
                >
                  <span className="chip-dot" style={{ background: CATEGORY_COLORS[key] || "#94a3b8" }} aria-hidden="true" />
                  {categoryDisplayName(key, key, locale)}
                </button>
              );
            })}
          </div>
        </section>

        <section className="section" style={{ paddingBottom: 10 }}>
          <div className="section-label">
            <span>{t("nav.timeWindow")}</span>
          </div>
          <div className="segmented" role="group" aria-label={t("nav.timeWindow")}>
            {TIME_RANGES.map((r) => (
              <button
                key={r.key}
                type="button"
                className={timeRange === r.key ? "active" : ""}
                onClick={() => {
                  void controller.setTimeRange(r.key);
                  closeDrawerIfMobile();
                }}
                title={t(r.hintKey)}
                aria-pressed={timeRange === r.key}
              >
                {t(r.labelKey)}
              </button>
            ))}
          </div>
          <div className="source-line" style={{ marginTop: 7 }}>
            {t(activeRangeHint)}
          </div>
        </section>

        <section className="section" style={{ paddingBottom: 8 }}>
          <div className="section-label">
            <span>{t("nav.layers")}</span>
          </div>
          <div className="toggle-row">
            <span>{t("layer.autoRotate")}</span>
            <button
              type="button"
              role="switch"
              aria-checked={autoRotate}
              aria-label={t("layer.autoRotate")}
              className={autoRotate ? "switch on" : "switch"}
              onClick={() => controller.toggleAutoRotate()}
            />
          </div>
          <div className="toggle-row">
            <span>{t("layer.graticule")}</span>
            <button
              type="button"
              role="switch"
              aria-checked={graticule}
              aria-label={t("layer.graticule")}
              className={graticule ? "switch on" : "switch"}
              onClick={() => controller.toggleGraticule()}
            />
          </div>
          <div className="toggle-row">
            <span>{t("layer.labels")}</span>
            <button
              type="button"
              role="switch"
              aria-checked={labels}
              aria-label={t("layer.labels")}
              className={labels ? "switch on" : "switch"}
              onClick={() => controller.toggleLabels()}
            />
          </div>
          <div className="toggle-row">
            <span>{t("layer.globe3d")}</span>
            <button
              type="button"
              role="switch"
              aria-checked={projection === "globe"}
              aria-label={t("layer.globe3d")}
              className={projection === "globe" ? "switch on" : "switch"}
              onClick={() => controller.toggleProjection()}
            />
          </div>
        </section>

        <section className="section" style={{ paddingBottom: 16 }}>
          <div className="section-label">
            <span>{t("nav.countries")}</span>
            <span className="mono" style={{ letterSpacing: 0 }}>
              {countries.length}
            </span>
          </div>
          <label className="country-search">
            <Search size={13} style={{ color: "var(--faint)", flexShrink: 0 }} aria-hidden="true" />
            <input
              type="text"
              value={countryQuery}
              onChange={(e) => setCountryQuery(e.target.value)}
              placeholder={t("nav.searchCountry")}
              aria-label={t("nav.searchCountry")}
            />
            {countryQuery && (
              <button type="button" onClick={() => setCountryQuery("")} aria-label={t("common.close")} style={{ color: "var(--faint)", display: "inline-flex" }}>
                <X size={12} />
              </button>
            )}
          </label>

          {!countryQuery && (
            <>
              <div className="section-label" style={{ marginBottom: 6 }}>
                <span>{t("nav.popular")}</span>
              </div>
              <div className="chips" style={{ marginBottom: 8 }}>
                {quick.map((c) => {
                  if (!c) return null;
                  const active = selectedCountry === c.code;
                  return (
                    <button
                      key={c.code}
                      type="button"
                      className={active ? "chip quick-country-chip active" : "chip quick-country-chip"}
                      onClick={() => {
                        void controller.selectCountry(c.code);
                        closeDrawerIfMobile();
                      }}
                      title={localizedCountryName(c, locale)}
                      aria-label={localizedCountryName(c, locale)}
                      aria-pressed={active}
                    >
                      <Flag code={c.code} emoji={c.flag} size={17} />
                      <span className="mono" style={{ fontSize: 10 }}>
                        {c.code}
                      </span>
                    </button>
                  );
                })}
              </div>
            </>
          )}

          {(countryQuery || browseAll) && (
            <div className="country-list scroll-thin" role="listbox" aria-label={t("nav.countries")}>
              {shownCountries.length === 0 && (
                <div style={{ fontSize: 11.5, color: "var(--faint)", padding: "6px 4px" }}>
                  {t("panel.noStories")}
                </div>
              )}
              {shownCountries.slice(0, 245).map((c) => {
                const active = selectedCountry === c.code;
                return (
                  <button
                    key={c.code}
                    type="button"
                    role="option"
                    aria-selected={active}
                    className={active ? "country-row active" : "country-row"}
                    onClick={() => {
                      void controller.selectCountry(c.code);
                      closeDrawerIfMobile();
                    }}
                  >
                    <Flag code={c.code} emoji={c.flag} size={17} />
                    <span className="c-name">{localizedCountryName(c, locale)}</span>
                    {typeof c.story_count === "number" && c.story_count > 0 && <span className="c-count">{c.story_count}</span>}
                  </button>
                );
              })}
            </div>
          )}

          {!countryQuery && countries.length > 0 && (
            <button type="button" className="link-button" onClick={() => setBrowseAll((v) => !v)} aria-expanded={browseAll}>
              {browseAll ? (
                <>
                  <ChevronUp size={12} /> {t("nav.showLess")}
                </>
              ) : (
                <>
                  <ChevronDown size={12} /> {t("nav.browseAll", { count: countries.length })}
                </>
              )}
            </button>
          )}
        </section>
      </div>

      <div className="panel-footer">
        <div className="source-line">
          <Database size={11} style={{ flexShrink: 0 }} aria-hidden="true" />
          <span>
            {health?.capabilities?.database?.backend || "db"} · {health?.capabilities?.cache?.backend || "cache"} ·{" "}
            {providers ? `${okProviders}/${enabledProviders}` : "—"}
          </span>
        </div>
        <div className="source-line" style={{ color: "var(--muted)", lineHeight: 1.55 }}>
          <Minus size={11} style={{ flexShrink: 0, opacity: 0.6 }} aria-hidden="true" />
          <span>{t("footer.dataPolicy")}</span>
        </div>
        <div style={{ display: "flex", gap: 10, marginTop: 2 }}>
          <button type="button" className="link-button" onClick={() => openModal("methodology")}>
            {t("nav.methodology")}
          </button>
          <button type="button" className="link-button" onClick={() => openModal("providers")}>
            {t("nav.providers")}
          </button>
        </div>
      </div>
    </aside>
  );
}
