"use client";

import { useEffect, useState } from "react";
import { ChevronRight, Globe } from "lucide-react";
import { cx, formatClock, localizedCountryName, timezoneLabel } from "@/lib/format";
import { regionDisplayName, translate } from "@/lib/i18n";
import { controller } from "@/store/controller";
import { useAtlas } from "@/store/useAtlas";
import Flag from "./Flag";

export default function ObservatoryStrip() {
  const locale = useAtlas((s) => s.uiLocale);
  const health = useAtlas((s) => s.health);
  const selectedCountry = useAtlas((s) => s.selectedCountry);
  const selectedRegion = useAtlas((s) => s.selectedRegion);
  const selectedLocationName = useAtlas((s) => s.selectedLocationName);
  const selectedStoryId = useAtlas((s) => s.selectedStoryId);
  const searchStatus = useAtlas((s) => s.searchStatus);
  const parsedQuery = useAtlas((s) => s.parsedQuery);
  const countries = useAtlas((s) => s.countries);
  const regions = useAtlas((s) => s.regions);
  const [now, setNow] = useState<Date | null>(null);
  const t = (key: string) => translate(locale, key);

  useEffect(() => {
    setNow(new Date());
    const timer = window.setInterval(() => setNow(new Date()), 1000);
    return () => window.clearInterval(timer);
  }, []);

  const country = selectedCountry ? countries.find((c) => c.code === selectedCountry) || null : null;
  const regionKey = selectedRegion || country?.macro_region || null;
  const regionName = regionKey ? regionDisplayName(regionKey, regions.find((r) => r.key === regionKey)?.name || regionKey, locale) : "";
  const countryName = country ? localizedCountryName(country, locale) : "";
  const tz = parsedQuery?.timezone || country?.timezone || "UTC";
  const searching = searchStatus === "searching";
  const online = Boolean(health && health.status !== "error");
  const statusLabel = searching ? t("observatory.scanning") : online ? t("observatory.live") : t("observatory.offline");
  const Chevron = locale === "ar" ? ChevronRight : ChevronRight;

  return (
    <div className="obs-strip" role="navigation" aria-label="Observatory context">
      <button type="button" className={cx("obs-crumb", !country && !selectedRegion && !selectedLocationName && "current")} onClick={() => void controller.goGlobal()}>
        <Globe size={12} aria-hidden="true" />
        {t("observatory.home")}
      </button>

      {regionKey && (
        <>
          <Chevron size={11} className="obs-sep" style={locale === "ar" ? { transform: "scaleX(-1)" } : undefined} aria-hidden="true" />
          <button
            type="button"
            className={cx("obs-crumb", !country && !selectedLocationName && "current")}
            onClick={() => void controller.selectRegion(regionKey)}
          >
            {regionName}
          </button>
        </>
      )}

      {country && (
        <>
          <Chevron size={11} className="obs-sep" style={locale === "ar" ? { transform: "scaleX(-1)" } : undefined} aria-hidden="true" />
          <button
            type="button"
            className={cx("obs-crumb", !selectedLocationName && !selectedStoryId && "current")}
            onClick={() => void controller.selectCountry(country.code)}
          >
            <Flag code={country.code} emoji={country.flag} size={14} />
            {countryName}
          </button>
        </>
      )}

      {selectedLocationName && (
        <>
          <Chevron size={11} className="obs-sep" style={locale === "ar" ? { transform: "scaleX(-1)" } : undefined} aria-hidden="true" />
          <span className="obs-crumb current">{selectedLocationName}</span>
        </>
      )}

      <span className="obs-sep" style={{ opacity: 0.4 }} aria-hidden="true">
        |
      </span>
      <span className={cx("obs-status", searching && "amber")} aria-live="polite">
        <span
          className="pulse-dot"
          style={{
            width: 5,
            height: 5,
            background: searching ? "var(--amber)" : online ? "var(--cyan)" : "var(--faint)",
            animation: searching || online ? undefined : "none",
            boxShadow: "none",
          }}
          aria-hidden="true"
        />
        <span className="obs-status-text">{statusLabel}</span>
      </span>
      <span className="obs-time">
        {now ? `${formatClock(now, tz, locale)} ${timezoneLabel(tz)}` : ""}
      </span>
    </div>
  );
}
