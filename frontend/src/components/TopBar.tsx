"use client";

import { useEffect, useState } from "react";
import {
  Activity,
  Info,
  Languages,
  PanelLeftClose,
  PanelLeftOpen,
  PanelRightClose,
  PanelRightOpen,
  SlidersHorizontal,
} from "lucide-react";
import { cx, formatClock, formatDateHeader, timezoneLabel } from "@/lib/format";
import { translate } from "@/lib/i18n";
import { controller } from "@/store/controller";
import { useAtlas } from "@/store/useAtlas";
import BrandMark from "./BrandMark";
import SearchBar from "./SearchBar";

export default function TopBar() {
  const locale = useAtlas((s) => s.uiLocale);
  const leftOpen = useAtlas((s) => s.leftOpen);
  const rightOpen = useAtlas((s) => s.rightOpen);
  const toggleLeft = useAtlas((s) => s.toggleLeft);
  const toggleRight = useAtlas((s) => s.toggleRight);
  const openModal = useAtlas((s) => s.openModal);
  const health = useAtlas((s) => s.health);
  const selectedCountry = useAtlas((s) => s.selectedCountry);
  const countries = useAtlas((s) => s.countries);
  const parsedQuery = useAtlas((s) => s.parsedQuery);
  const [now, setNow] = useState<Date | null>(null);
  const t = (key: string) => translate(locale, key);

  useEffect(() => {
    setNow(new Date());
    const timer = window.setInterval(() => setNow(new Date()), 1000);
    return () => window.clearInterval(timer);
  }, []);

  const country = selectedCountry ? countries.find((c) => c.code === selectedCountry) : null;
  const tz = country?.timezone || parsedQuery?.timezone || "UTC";
  const tzShort = timezoneLabel(tz);
  const healthy = health?.status === "ok" || health?.status === "healthy";
  const liveCount = health?.capabilities?.providers_enabled?.length || 0;

  return (
    <header className="topbar">
      <button
        type="button"
        className="brand"
        onClick={() => void controller.goGlobal()}
        title={t("nav.reset")}
        aria-label="ATLAS PULSE — Global view"
      >
        <BrandMark size={36} />
        <span>
          <span className="brand-name" style={{ display: "block" }}>
            ATLAS PULSE
          </span>
          <span className="brand-tagline" style={{ display: "block" }}>
            {t("brand.tagline")}
          </span>
        </span>
      </button>

      <div className="topbar-center">
        <SearchBar />
      </div>

      <div className="topbar-actions">
        <button
          type="button"
          className="icon-button mobile-only"
          onClick={toggleLeft}
          aria-label={t("nav.filters")}
          title={t("nav.filters")}
        >
          <SlidersHorizontal size={16} />
        </button>

        <div className="clock-box" aria-live="off">
          <div className="clock-primary">
            <span
              className="pulse-dot"
              style={{
                width: 6,
                height: 6,
                background: healthy ? "var(--green)" : "var(--amber)",
                animation: "none",
                boxShadow: healthy ? "0 0 8px rgba(94,214,160,0.5)" : "0 0 8px rgba(255,184,107,0.4)",
              }}
              aria-hidden="true"
            />
            <span>{now ? formatClock(now, tz, locale) : "--:--:--"}</span>
          </div>
          <div className="clock-secondary">
            {now ? formatDateHeader(now, tz, locale) : ""} · {tzShort}
          </div>
        </div>

        <button
          type="button"
          className={cx("icon-button desktop-only", leftOpen && "active")}
          onClick={toggleLeft}
          aria-label={leftOpen ? t("nav.collapse") : t("nav.expand")}
          title={leftOpen ? t("nav.collapse") : t("nav.expand")}
          aria-pressed={leftOpen}
        >
          {leftOpen ? <PanelLeftClose size={16} /> : <PanelLeftOpen size={16} />}
        </button>

        <button
          type="button"
          className="icon-button"
          onClick={() => openModal("providers")}
          aria-label={t("nav.providers")}
          title={`${t("nav.providers")}${liveCount ? ` · ${liveCount}` : ""}`}
        >
          <Activity size={16} />
        </button>

        <button
          type="button"
          className="icon-button"
          onClick={() => openModal("language")}
          aria-label={t("nav.language")}
          title={t("nav.language")}
          style={{ width: "auto", padding: "0 9px", gap: 5 }}
        >
          <Languages size={15} />
          <span className="mono" style={{ fontSize: 10, textTransform: "uppercase" }}>
            {locale}
          </span>
        </button>

        <button
          type="button"
          className="icon-button desktop-only"
          onClick={() => openModal("methodology")}
          aria-label={t("nav.methodology")}
          title={t("nav.methodology")}
        >
          <Info size={16} />
        </button>

        <button
          type="button"
          className={cx("icon-button desktop-only", rightOpen && "active")}
          onClick={toggleRight}
          aria-label={rightOpen ? t("nav.collapse") : t("nav.expand")}
          title={rightOpen ? t("nav.collapse") : t("nav.expand")}
          aria-pressed={rightOpen}
        >
          {rightOpen ? <PanelRightClose size={16} /> : <PanelRightOpen size={16} />}
        </button>
      </div>
    </header>
  );
}
