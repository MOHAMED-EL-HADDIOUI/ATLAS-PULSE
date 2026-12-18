"use client";

import { AnimatePresence, motion } from "framer-motion";
import { Check, Info, PanelLeftOpen, Radar, TriangleAlert } from "lucide-react";
import { cx } from "@/lib/format";
import { translate } from "@/lib/i18n";
import { useAtlas } from "@/store/useAtlas";
import BrandMark from "./BrandMark";

export function BootScreen() {
  const booted = useAtlas((s) => s.booted);
  const locale = useAtlas((s) => s.uiLocale);
  return (
    <AnimatePresence>
      {!booted && (
        <motion.div
          className="boot-screen"
          initial={{ opacity: 1 }}
          exit={{ opacity: 0 }}
          transition={{ duration: 0.55, ease: "easeOut" }}
          role="status"
          aria-live="polite"
          data-testid="boot-screen"
        >
          <div className="boot-inner">
            <BrandMark className="boot-mark" size={74} />
            <div className="boot-title">ATLAS PULSE</div>
            <div className="boot-sub">
              {translate(locale, "brand.tagline")}
              <br />
              {translate(locale, "map.loading")}
            </div>
            <div className="boot-bar" />
          </div>
        </motion.div>
      )}
    </AnimatePresence>
  );
}

export function DemoRibbon() {
  const locale = useAtlas((s) => s.uiLocale);
  const health = useAtlas((s) => s.health);
  const result = useAtlas((s) => s.result);
  const demo = Boolean(health?.demo_mode || result?.is_demo);
  if (!demo) return null;
  return (
    <div className="demo-ribbon" role="status" data-testid="demo-ribbon">
      <TriangleAlert size={11} aria-hidden="true" />
      {translate(locale, "panel.demoBanner")}
    </div>
  );
}

export function Toast() {
  const toast = useAtlas((s) => s.toast);
  const clearToast = useAtlas((s) => s.clearToast);
  return (
    <AnimatePresence>
      {toast && (
        <motion.button
          key={toast.id}
          type="button"
          className={cx("toast", toast.tone)}
          initial={{ opacity: 0, y: 12, scale: 0.97 }}
          animate={{ opacity: 1, y: 0, scale: 1 }}
          exit={{ opacity: 0, y: 8, scale: 0.97 }}
          transition={{ duration: 0.22, ease: [0.22, 1, 0.36, 1] }}
          onClick={() => clearToast(toast.id)}
          role="status"
          data-testid="toast"
        >
          {toast.tone === "success" ? <Check size={14} aria-hidden="true" /> : toast.tone === "error" ? <TriangleAlert size={14} aria-hidden="true" /> : <Info size={14} aria-hidden="true" />}
          <span>{toast.message}</span>
        </motion.button>
      )}
    </AnimatePresence>
  );
}

export function RestorePanels() {
  const locale = useAtlas((s) => s.uiLocale);
  const leftOpen = useAtlas((s) => s.leftOpen);
  const rightOpen = useAtlas((s) => s.rightOpen);
  const setPanels = useAtlas((s) => s.setPanels);
  if (leftOpen || rightOpen) return null;
  return (
    <button type="button" className="restore-panels" onClick={() => setPanels(true, true)}>
      <PanelLeftOpen size={14} aria-hidden="true" />
      {translate(locale, "nav.restorePanels")}
    </button>
  );
}

export function ScanOverlay() {
  const searching = useAtlas((s) => s.searchStatus === "searching");
  const locale = useAtlas((s) => s.uiLocale);
  const parsed = useAtlas((s) => s.parsedQuery);
  const events = useAtlas((s) => s.events);
  const t = (key: string) => translate(locale, key);

  let stage = "stage.providers";
  const names = new Set(events.map((e) => e.event));
  if (names.has("articles_deduplicated")) stage = "stage.extract_locations";
  if (names.has("locations_extracted")) stage = "stage.geocode";
  if (names.has("geocoding_completed")) stage = "stage.cluster_rank";
  if (names.has("stories_ranked")) stage = "stage.synthesize";
  if (names.has("synthesis_completed")) stage = "stage.complete";

  return (
    <AnimatePresence>
      {searching && (
        <motion.div
          className="scan-overlay"
          initial={{ opacity: 0, scale: 0.95 }}
          animate={{ opacity: 1, scale: 1 }}
          exit={{ opacity: 0, scale: 1.03 }}
          transition={{ duration: 0.4, ease: [0.22, 1, 0.36, 1] }}
          aria-hidden="true"
          data-testid="scan-overlay"
        >
          <div className="scan-ring" />
          <div className="scan-ring r2" />
          <div className="scan-ring r3" />
          <div className="scan-sweep" />
          <div className="scan-cross" />
          <div className="scan-meta">
            <Radar size={11} style={{ verticalAlign: "-1px", marginInlineEnd: 5 }} />
            {t(stage)}
          </div>
          <div className="scan-label">{t("observatory.scanning")}</div>
        </motion.div>
      )}
    </AnimatePresence>
  );
}
