"use client";

import { useRef, type ReactNode } from "react";
import { ChevronUp, Globe, Newspaper } from "lucide-react";
import { localizedCountryName } from "@/lib/format";
import { regionDisplayName, translate } from "@/lib/i18n";
import { useAtlas, type MobileSheet as SheetState } from "@/store/useAtlas";
import { SideContent } from "./RightPanel";
import Flag from "./Flag";

export default function MobileSheet() {
  const sheet = useAtlas((s) => s.mobileSheet);
  const setSheet = useAtlas((s) => s.setMobileSheet);
  const locale = useAtlas((s) => s.uiLocale);
  const countries = useAtlas((s) => s.countries);
  const regions = useAtlas((s) => s.regions);
  const selectedCountry = useAtlas((s) => s.selectedCountry);
  const selectedRegion = useAtlas((s) => s.selectedRegion);
  const selectedLocationName = useAtlas((s) => s.selectedLocationName);
  const selectedStoryId = useAtlas((s) => s.selectedStoryId);
  const selectedStory = useAtlas((s) => s.selectedStory);
  const result = useAtlas((s) => s.result);
  const partialStories = useAtlas((s) => s.partialStories);
  const searchStatus = useAtlas((s) => s.searchStatus);
  const searchError = useAtlas((s) => s.searchError);
  const startYRef = useRef<number | null>(null);
  const movedRef = useRef(false);
  const t = (key: string) => translate(locale, key);

  const cycle = (dir: 1 | -1) => {
    const order: SheetState[] = ["peek", "half", "full"];
    const idx = order.indexOf(sheet);
    if (dir > 0) setSheet(order[Math.min(order.length - 1, idx + 1)]);
    else setSheet(order[Math.max(0, idx - 1)]);
  };

  const country = selectedCountry ? countries.find((c) => c.code === selectedCountry) : null;
  const regionName = selectedRegion ? regionDisplayName(selectedRegion, regions.find((r) => r.key === selectedRegion)?.name || selectedRegion, locale) : "";

  let icon: ReactNode = <Globe size={19} style={{ color: "var(--cyan)" }} aria-hidden="true" />;
  let title = t("region.global");
  let sub = "";
  if (selectedStoryId && selectedStory) {
    icon = country ? <Flag code={country.code} emoji={country.flag} size={24} /> : <Newspaper size={18} style={{ color: "var(--cyan)" }} aria-hidden="true" />;
    title = selectedStory.title;
    sub = `${selectedStory.source_name}${selectedStory.location ? ` · ${selectedStory.location.name}` : ""}`;
  } else if (selectedLocationName) {
    icon = country ? <Flag code={country.code} emoji={country.flag} size={24} /> : icon;
    title = `${selectedLocationName}${country ? `, ${localizedCountryName(country, locale)}` : ""}`;
    sub = `${(result?.stories || []).length} ${t("common.stories")}`;
  } else if (country) {
    icon = <Flag code={country.code} emoji={country.flag} size={26} />;
    title = localizedCountryName(country, locale);
    const n = result?.statistics?.total_stories ?? (result?.stories.length ?? 0);
    sub = searchStatus === "searching" && !result ? t("search.searching") : `${n} ${n === 1 ? t("common.story") : t("common.stories")}`;
  } else if (regionName) {
    title = regionName;
    const n = result?.statistics?.total_stories ?? (result?.stories.length ?? 0);
    sub = searchStatus === "searching" && !result ? t("search.searching") : `${n} ${n === 1 ? t("common.story") : t("common.stories")}`;
  } else {
    const n = result?.statistics?.total_stories ?? (result?.stories.length ?? partialStories?.length ?? 0);
    sub = searchStatus === "error" ? searchError || t("errors.generic") : searchStatus === "searching" && !result ? t("panel.loadingGlobal") : `${n} ${t("common.stories")} · ${t("panel.latestReporting")}`;
  }

  return (
    <div className="mobile-sheet glass" data-testid="mobile-sheet" data-sheet={sheet}>
      <div
        className="mobile-sheet-handle"
        role="button"
        tabIndex={0}
        aria-label={sheet === "full" ? t("nav.collapse") : t("nav.expand")}
        onClick={() => {
          if (movedRef.current) {
            movedRef.current = false;
            return;
          }
          cycle(sheet === "peek" ? 1 : sheet === "full" ? -1 : 1);
        }}
        onKeyDown={(e) => {
          if (e.key === "Enter" || e.key === " ") {
            e.preventDefault();
            cycle(sheet === "full" ? -1 : 1);
          }
        }}
        onPointerDown={(e) => {
          startYRef.current = e.clientY;
          movedRef.current = false;
          try {
            e.currentTarget.setPointerCapture(e.pointerId);
          } catch {
            // ignore
          }
        }}
        onPointerUp={(e) => {
          const start = startYRef.current;
          startYRef.current = null;
          if (start === null) return;
          const dy = e.clientY - start;
          if (dy < -26) {
            movedRef.current = true;
            cycle(1);
          } else if (dy > 26) {
            movedRef.current = true;
            cycle(-1);
          }
        }}
      />
      <div className="sheet-peek" onClick={() => setSheet("half")} data-testid="sheet-peek">
        <span className="sp-flag">{icon}</span>
        <div className="sp-body">
          <div className="sp-title" dir="auto">
            {title}
          </div>
          <div className="sp-sub" dir="auto">
            {sub}
          </div>
        </div>
        <span className="sp-btn">
          <ChevronUp size={12} aria-hidden="true" /> {t("nav.expand")}
        </span>
      </div>
      <div className="sheet-content">
        <SideContent mobile />
      </div>
    </div>
  );
}
