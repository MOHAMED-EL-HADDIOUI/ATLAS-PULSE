"use client";

import { useEffect, type ReactNode } from "react";
import { AnimatePresence, motion } from "framer-motion";
import { Activity, Check, Database, Globe, RefreshCw, Server, Sparkles, TriangleAlert, X } from "lucide-react";
import { cx, formatDate } from "@/lib/format";
import { translate } from "@/lib/i18n";
import type { UiLocale } from "@/lib/types";
import { controller } from "@/store/controller";
import { useAtlas } from "@/store/useAtlas";

const LOCALES: { code: UiLocale; native: string; label: string; dir: string }[] = [
  { code: "en", native: "English", label: "English · LTR", dir: "ltr" },
  { code: "fr", native: "Français", label: "Français · LTR", dir: "ltr" },
  { code: "ar", native: "العربية", label: "Arabic · RTL", dir: "rtl" },
];

function ModalShell({ title, children, testId }: { title: string; children: ReactNode; testId: string }) {
  const locale = useAtlas((s) => s.uiLocale);
  const closeModal = useAtlas((s) => s.closeModal);
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        e.stopPropagation();
        closeModal();
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [closeModal]);
  return (
    <motion.div
      className="modal-scrim"
      initial={{ opacity: 0 }}
      animate={{ opacity: 1 }}
      exit={{ opacity: 0 }}
      transition={{ duration: 0.18 }}
      onClick={closeModal}
      data-testid={testId}
    >
      <motion.div
        className="modal-card"
        role="dialog"
        aria-modal="true"
        aria-label={title}
        initial={{ opacity: 0, y: 16, scale: 0.98 }}
        animate={{ opacity: 1, y: 0, scale: 1 }}
        exit={{ opacity: 0, y: 10, scale: 0.98 }}
        transition={{ duration: 0.24, ease: [0.22, 1, 0.36, 1] }}
        onClick={(e) => e.stopPropagation()}
      >
        <div className="modal-head">
          <h2 className="modal-title">{title}</h2>
          <button type="button" className="icon-button sm" onClick={closeModal} aria-label={translate(locale, "common.close")} title={translate(locale, "common.close")}>
            <X size={15} />
          </button>
        </div>
        <div className="modal-body scroll-thin">{children}</div>
      </motion.div>
    </motion.div>
  );
}

function MethodologyModal() {
  const locale = useAtlas((s) => s.uiLocale);
  const t = (k: string) => translate(locale, k);
  return (
    <ModalShell title={t("modal.methodology.title")} testId="modal-methodology">
      <p>{t("modal.methodology.p1")}</p>
      <p>{t("modal.methodology.p2")}</p>
      <p>{t("modal.methodology.p3")}</p>
      <p>{t("modal.methodology.p4")}</p>
      <p className="disclaimer-note" style={{ marginTop: 12 }}>
        {t("modal.methodology.link")}
      </p>
    </ModalShell>
  );
}

function LanguageModal() {
  const locale = useAtlas((s) => s.uiLocale);
  return (
    <ModalShell title={translate(locale, "nav.language")} testId="modal-language">
      {LOCALES.map((l) => (
        <button
          key={l.code}
          type="button"
          className={cx("lang-option", locale === l.code && "active")}
          onClick={() => {
            controller.setUiLocale(l.code);
            controller.showToast(l.code === "ar" ? "تم تغيير لغة الواجهة إلى العربية" : l.code === "fr" ? "Langue de l'interface : Français" : "Interface language: English", "success");
          }}
          lang={l.code}
          dir={l.dir}
          aria-pressed={locale === l.code}
          data-testid={`lang-${l.code}`}
        >
          <span>
            <span className="lo-native">{l.native}</span>
            <span className="lo-label" style={{ display: "block" }}>
              {l.label}
            </span>
          </span>
          {locale === l.code && <Check size={16} style={{ color: "var(--cyan)" }} aria-hidden="true" />}
        </button>
      ))}
    </ModalShell>
  );
}

function ProvidersModal() {
  const locale = useAtlas((s) => s.uiLocale);
  const providers = useAtlas((s) => s.providers);
  const health = useAtlas((s) => s.health);
  const t = (k: string, vars?: Record<string, string | number>) => translate(locale, k, vars);
  const list = providers?.providers || [];
  const llm = providers?.llm;
  const cache = providers?.cache;
  const geo = providers?.geocoder || {};
  const gaz = (geo.gazetteer as Record<string, unknown> | undefined) || (health?.capabilities?.geocoder?.gazetteer as Record<string, unknown> | undefined) || {};
  const geoPrimary = String(geo.primary ?? health?.capabilities?.geocoder?.primary ?? "gazetteer");
  const geoRemote = String(geo.remote ?? health?.capabilities?.geocoder?.remote ?? "nominatim");

  return (
    <ModalShell title={t("modal.providers.title")} testId="modal-providers">
      <div style={{ display: "flex", justifyContent: "flex-end", marginBottom: 6 }}>
        <button type="button" className="small-btn" onClick={() => void controller.refreshProviders()}>
          <RefreshCw size={12} aria-hidden="true" /> {t("modal.providers.refresh")}
        </button>
      </div>

      {list.map((p) => {
        const st = p.stats;
        const ok = Boolean(st.last_success_at) && !st.rate_limited && st.consecutive_failures === 0;
        const warn = !ok && (Boolean(st.last_success_at) || st.rate_limited);
        return (
          <div key={p.name} className="provider-row">
            <span className={cx("p-ic", ok && "ok")} aria-hidden="true">
              {p.kind === "rss" || p.kind === "official" ? <Globe size={15} /> : p.kind === "gdelt" ? <Activity size={15} /> : <Server size={15} />}
            </span>
            <div style={{ flex: 1, minWidth: 0 }}>
              <div className="p-name">
                <span>{p.label}</span>
                <span className={cx("meta-tag", !p.enabled ? "amber" : ok ? "green" : warn ? "amber" : "cyan")}>
                  {p.enabled ? t("modal.providers.enabled") : t("modal.providers.disabled")}
                </span>
                {st.rate_limited && <span className="meta-tag amber">{t("modal.providers.rateLimited")}</span>}
                {!ok && !warn && st.runs > 0 && <span className="meta-tag coral">{t("modal.providers.lastError")}</span>}
              </div>
              {p.description && <div className="p-desc">{p.description}</div>}
              <div className="p-stats">
                {t("modal.providers.runs", { runs: st.runs, articles: st.articles_total })}
                {st.last_run_at ? ` · ${formatDate(st.last_run_at, undefined, locale, "short")}` : ""}
                {st.last_latency_ms != null ? ` · ${Math.round(st.last_latency_ms)} ms` : ""}
                {st.last_articles != null ? ` · ${st.last_articles}` : ""}
              </div>
              {st.last_error && <div className="p-err">{st.last_error}</div>}
            </div>
          </div>
        );
      })}

      <h3 className="sub-label" style={{ marginTop: 18, fontSize: 13 }}>
        <Sparkles size={13} aria-hidden="true" /> {t("modal.providers.llm")}
      </h3>
      <div className="provider-row">
        <span className={cx("p-ic", llm?.enabled && "ok")} aria-hidden="true">
          <Sparkles size={15} />
        </span>
        <div style={{ flex: 1, minWidth: 0 }}>
          <div className="p-name">
            <span>{llm?.model || llm?.provider || "—"}</span>
            <span className={cx("meta-tag", llm?.enabled ? "green" : "amber")}>
              {llm?.enabled ? t("modal.providers.configured") : t("modal.providers.notConfigured")}
            </span>
          </div>
          <div className="p-desc">{llm?.note || "Provider-independent OpenAI-compatible model interface."}</div>
          <div className="p-stats">
            {llm?.mode || "extractive"} {llm?.base_url ? ` · ${llm.base_url}` : ""}
          </div>
        </div>
      </div>

      <h3 className="sub-label" style={{ marginTop: 14, fontSize: 13 }}>
        <Globe size={13} aria-hidden="true" /> {t("modal.providers.geocoder")}
      </h3>
      <div className="provider-row">
        <span className={cx("p-ic", okIcon(gaz.loaded))} aria-hidden="true">
          <Globe size={15} />
        </span>
        <div style={{ flex: 1, minWidth: 0 }}>
          <div className="p-name">
            <span>
              {geoPrimary} + {geoRemote}
            </span>
            <span className="meta-tag cyan">gazetteer {gaz.loaded ? "loaded" : "lazy"}</span>
          </div>
          <div className="p-desc">
            GeoNames gazetteer offline lookup with cached, rate-limited OpenStreetMap Nominatim fallback. Coordinates are never invented.
          </div>
          <div className="p-stats">
            {gaz.cities != null ? `${gaz.cities} cities` : ""}
            {gaz.admin1_regions != null ? ` · ${gaz.admin1_regions} admin-1 regions` : ""}
            {gaz.aliases != null ? ` · ${gaz.aliases} aliases` : ""}
          </div>
        </div>
      </div>

      <h3 className="sub-label" style={{ marginTop: 14, fontSize: 13 }}>
        <Database size={13} aria-hidden="true" /> {t("modal.providers.cache")}
      </h3>
      <div className="provider-row">
        <span className="p-ic ok" aria-hidden="true">
          <Database size={15} />
        </span>
        <div style={{ flex: 1, minWidth: 0 }}>
          <div className="p-name">
            <span>{cache?.backend || health?.capabilities?.cache?.backend || "cache"}</span>
            <span className="meta-tag">SSE</span>
            <span className="meta-tag">{health?.capabilities?.database?.backend || "db"}</span>
          </div>
          <div className="p-desc">
            Cache hits {cache?.hits ?? 0} · misses {cache?.misses ?? 0}. Realtime transport: {health?.capabilities?.realtime || "server-sent events"}.
          </div>
          {providers?.generated_at && <div className="p-stats">Updated {formatDate(providers.generated_at, undefined, locale, "medium")}</div>}
        </div>
      </div>

      {providers?.demo_mode && (
        <div className="unlocated-card" style={{ marginTop: 14, marginBottom: 0 }}>
          <TriangleAlert size={15} className="ic" aria-hidden="true" />
          <div>
            <h5>{t("panel.demo")}</h5>
            <p>{t("panel.demoBanner")}</p>
          </div>
        </div>
      )}
    </ModalShell>
  );
}

function okIcon(flag: unknown): string | undefined {
  return flag ? "ok" : undefined;
}

export default function Modals() {
  const modal = useAtlas((s) => s.modal);
  return (
    <AnimatePresence>
      {modal === "methodology" && <MethodologyModal key="methodology" />}
      {modal === "language" && <LanguageModal key="language" />}
      {modal === "providers" && <ProvidersModal key="providers" />}
    </AnimatePresence>
  );
}
