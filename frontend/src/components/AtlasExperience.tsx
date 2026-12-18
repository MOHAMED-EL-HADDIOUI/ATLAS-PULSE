"use client";

import { useEffect, useState } from "react";
import dynamic from "next/dynamic";
import { Activity, Globe, PanelLeftOpen } from "lucide-react";
import { cx } from "@/lib/format";
import { translate } from "@/lib/i18n";
import { controller } from "@/store/controller";
import { useAtlas } from "@/store/useAtlas";
import LeftPanel from "./LeftPanel";
import MapControls from "./MapControls";
import MobileSheet from "./MobileSheet";
import Modals from "./Modals";
import ObservatoryStrip from "./ObservatoryStrip";
import { BootScreen, DemoRibbon, RestorePanels, ScanOverlay, Toast } from "./Overlays";
import RightPanel from "./RightPanel";
import TimelineBar from "./TimelineBar";
import TopBar from "./TopBar";

const GlobeCanvas = dynamic(() => import("./GlobeCanvas"), {
  ssr: false,
  loading: () => <div className="map-layer" aria-hidden="true" />,
});

function Rail() {
  const locale = useAtlas((s) => s.uiLocale);
  const toggleLeft = useAtlas((s) => s.toggleLeft);
  const openModal = useAtlas((s) => s.openModal);
  const t = (key: string) => translate(locale, key);
  return (
    <div className="rail" aria-label="Quick controls">
      <div className="rail-card glass-soft">
        <button type="button" className="icon-button sm" onClick={toggleLeft} aria-label={t("nav.expand")} title={t("nav.expand")} data-testid="expand-left">
          <PanelLeftOpen size={15} />
        </button>
        <button type="button" className="icon-button sm" onClick={() => void controller.resetView()} aria-label={t("nav.reset")} title={t("nav.reset")}>
          <Globe size={15} />
        </button>
        <button type="button" className="icon-button sm" onClick={() => openModal("providers")} aria-label={t("nav.providers")} title={t("nav.providers")}>
          <Activity size={15} />
        </button>
      </div>
    </div>
  );
}

export default function AtlasExperience() {
  const locale = useAtlas((s) => s.uiLocale);
  const health = useAtlas((s) => s.health);
  const result = useAtlas((s) => s.result);
  const leftOpen = useAtlas((s) => s.leftOpen);
  const rightOpen = useAtlas((s) => s.rightOpen);
  const mobileSheet = useAtlas((s) => s.mobileSheet);
  const [isMobile, setIsMobile] = useState(false);

  useEffect(() => {
    void controller.boot();
  }, []);

  // Mobile layout detection + initial panel state.
  useEffect(() => {
    const mq = window.matchMedia("(max-width: 1023px)");
    const apply = () => {
      const m = mq.matches;
      setIsMobile(m);
      if (m) {
        const st = useAtlas.getState();
        if (st.leftOpen) useAtlas.setState({ leftOpen: false });
      }
    };
    apply();
    mq.addEventListener("change", apply);
    return () => mq.removeEventListener("change", apply);
  }, []);

  // Global Escape handling (modals handle their own).
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key !== "Escape") return;
      const st = useAtlas.getState();
      if (st.modal) return;
      if (st.selectedStoryId) {
        controller.closeStory();
        if (window.innerWidth < 1024) st.setMobileSheet("half");
        return;
      }
      if (window.innerWidth < 1024 && st.leftOpen) {
        st.toggleLeft();
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  const demo = Boolean(health?.demo_mode || result?.is_demo);
  const shellClass = cx(
    "app-shell",
    !leftOpen && "left-closed",
    !rightOpen && "right-closed",
    isMobile ? `sheet-${mobileSheet}` : "",
    demo && "has-demo",
  );

  return (
    <div className={shellClass} data-testid="app-shell">
      <GlobeCanvas />
      <div className="map-vignette" aria-hidden="true" />

      <ScanOverlay />
      <DemoRibbon />
      <TopBar />

      <LeftPanel />
      {isMobile && leftOpen && (
        <div className="drawer-scrim" onClick={() => useAtlas.getState().toggleLeft()} aria-hidden="true" data-testid="drawer-scrim" />
      )}
      {!isMobile && <RightPanel />}
      {!leftOpen && !isMobile && <Rail />}
      <RestorePanels />

      <div className="center-top">
        <ObservatoryStrip />
      </div>
      <div className="center-bottom">
        <TimelineBar />
      </div>
      <MapControls />

      <div className="map-attribution" aria-hidden="true">
        Earth imagery: NASA Blue Marble / Black Marble composite (three-globe) · Boundaries: Natural Earth · Gazetteer: GeoNames (CC BY 4.0) · Coverage: GDELT DOC 2.0 &amp; publisher RSS/Atom feeds · Engine: MapLibre GL JS
      </div>

      {isMobile && <MobileSheet />}
      <Modals />
      <Toast />
      <BootScreen />
    </div>
  );
}
