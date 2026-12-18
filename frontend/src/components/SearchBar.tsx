"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import { AnimatePresence, motion } from "framer-motion";
import { Check, MapPin, Search, X } from "lucide-react";
import { localizedCountryName, targetLabel } from "@/lib/format";
import { categoryDisplayName, translate } from "@/lib/i18n";
import type { PipelineStageKey } from "@/lib/types";
import { controller } from "@/store/controller";
import { useAtlas } from "@/store/useAtlas";
import { cx } from "@/lib/format";
import Flag from "./Flag";

const EXAMPLE_KEYS = [
  "search.examples.1",
  "search.examples.2",
  "search.examples.3",
  "search.examples.4",
  "search.examples.5",
  "search.examples.6",
];

const STAGES: { key: PipelineStageKey; labelKey: string; event: string }[] = [
  { key: "query_parsed", labelKey: "stage.query_parsed", event: "search_started" },
  { key: "providers", labelKey: "stage.providers", event: "articles_received" },
  { key: "deduplicate", labelKey: "stage.deduplicate", event: "articles_deduplicated" },
  { key: "extract_locations", labelKey: "stage.extract_locations", event: "locations_extracted" },
  { key: "geocode", labelKey: "stage.geocode", event: "geocoding_completed" },
  { key: "cluster_rank", labelKey: "stage.cluster_rank", event: "stories_ranked" },
  { key: "synthesize", labelKey: "stage.synthesize", event: "synthesis_completed" },
  { key: "complete", labelKey: "stage.complete", event: "search_completed" },
];

function useElapsed(active: boolean): number {
  const [ms, setMs] = useState(0);
  const startRef = useRef<number>(0);
  useEffect(() => {
    if (!active) return;
    startRef.current = Date.now();
    setMs(0);
    const t = window.setInterval(() => setMs(Date.now() - startRef.current), 100);
    return () => window.clearInterval(t);
  }, [active]);
  return ms;
}

function PipelinePanel() {
  const locale = useAtlas((s) => s.uiLocale);
  const parsed = useAtlas((s) => s.parsedQuery);
  const events = useAtlas((s) => s.events);
  const liveProviders = useAtlas((s) => s.liveProviders);
  const liveRaw = useAtlas((s) => s.liveRaw);
  const liveUnique = useAtlas((s) => s.liveUnique);
  const liveLocated = useAtlas((s) => s.liveLocated);
  const liveStories = useAtlas((s) => s.liveStories);
  const searchStatus = useAtlas((s) => s.searchStatus);
  const countries = useAtlas((s) => s.countries);
  const elapsed = useElapsed(searchStatus === "searching");
  const t = (key: string, vars?: Record<string, string | number>) => translate(locale, key, vars);

  const eventIndex = useMemo(() => {
    const map = new Map<string, number>();
    events.forEach((ev, i) => {
      if (ev.event === "articles_received" && (ev.data as { aggregate?: boolean }).aggregate) {
        if (!map.has("articles_received:aggregate")) map.set("articles_received:aggregate", i);
        return;
      }
      if (!map.has(ev.event)) map.set(ev.event, i);
      map.set(ev.event, i);
    });
    return map;
  }, [events]);

  // A stage is done when its own event arrived or any later stage's event arrived.
  const done = useMemo(() => {
    const result: Record<string, boolean> = {};
    let laterSeen = false;
    for (let i = STAGES.length - 1; i >= 0; i--) {
      const st = STAGES[i];
      let seen = eventIndex.has(st.event);
      if (st.key === "query_parsed") seen = Boolean(parsed) || laterSeen;
      if (st.key === "providers") seen = eventIndex.has("articles_received:aggregate") || laterSeen;
      result[st.key] = seen || laterSeen;
      if (result[st.key]) laterSeen = true;
    }
    if (searchStatus === "complete") {
      STAGES.forEach((s) => (result[s.key] = true));
    }
    return result;
  }, [eventIndex, parsed, searchStatus]);

  const activeStage = STAGES.find((s) => !done[s.key])?.key || null;
  const countryObj = parsed?.country ? countries.find((c) => c.code === parsed.country) : null;
  const doneProviders = liveProviders.filter((p) => p.status !== "started");

  const stageMeta = (key: PipelineStageKey): string => {
    switch (key) {
      case "query_parsed":
        return parsed ? targetLabel(parsed, countryObj, locale) : "";
      case "providers":
        return liveProviders.length ? `${doneProviders.length}/${liveProviders.length}${liveRaw ? ` · ${liveRaw}` : ""}` : "";
      case "deduplicate":
        return liveUnique !== null ? `${liveUnique}` : "";
      case "extract_locations":
        return liveLocated !== null ? `${liveLocated}` : "";
      case "cluster_rank":
        return liveStories !== null ? `${liveStories}` : "";
      default:
        return "";
    }
  };

  const dateKey = parsed ? `range.${parsed.date_range === "yesterday" ? "today" : parsed.date_range}` : "";
  const dateLabel = parsed
    ? translate(locale, dateKey) === dateKey
      ? translate(locale, "range.custom")
      : translate(locale, dateKey)
    : "";

  return (
    <div className="pipeline-panel">
      <div className="pipeline-head">
        <div className="pipeline-title">
          <span className="pulse-dot" />
          <span>{t("search.searching")}</span>
        </div>
        <span className="mono" style={{ fontSize: 10.5, color: "var(--muted)" }}>
          {(elapsed / 1000).toFixed(1)}s
        </span>
      </div>

      {parsed && (
        <div className="intent-chips" aria-label={t("search.intent")}>
          <span className="intent-chip">
            {parsed.city_location ? (
              <>
                <MapPin size={11} />
                {parsed.city}
                {parsed.country ? ` · ${localizedCountryName(countryObj, locale, parsed.country_name || parsed.country)}` : ""}
              </>
            ) : parsed.country ? (
              <>
                <Flag code={parsed.country} emoji={countryObj?.flag} size={15} />
                {localizedCountryName(countryObj, locale, parsed.country_name || parsed.country)}
              </>
            ) : parsed.region ? (
              <>
                <MapPin size={11} />
                {t(`region.${parsed.region}`) === `region.${parsed.region}` ? parsed.region_name || parsed.region : t(`region.${parsed.region}`)}
              </>
            ) : (
              <>🌍 {t("region.global")}</>
            )}
          </span>
          <span className="intent-chip">
            {dateLabel}
          </span>
          {parsed.categories.slice(0, 3).map((c) => (
            <span key={c} className="intent-chip">
              {categoryDisplayName(c, c, locale)}
            </span>
          ))}
          {parsed.keywords.slice(0, 3).map((k) => (
            <span key={k} className="intent-chip dim">
              {k}
            </span>
          ))}
          <span className="intent-chip dim">{t(`search.sort.${parsed.sort}`)}</span>
          <span className="intent-chip dim">{t("search.limit", { count: parsed.limit })}</span>
        </div>
      )}

      <div className="stage-list" role="status" aria-live="polite">
        {STAGES.map((st) => {
          const isDone = Boolean(done[st.key]);
          const isActive = activeStage === st.key;
          const meta = stageMeta(st.key);
          return (
            <div key={st.key} className={cx("stage-row", isDone && "done", isActive && "active")}>
              <span className="stage-dot">
                {isDone ? <Check size={10} strokeWidth={3} /> : isActive ? <span className="pulse-dot" style={{ width: 5, height: 5 }} /> : null}
              </span>
              <span>{t(st.labelKey)}</span>
              {meta ? <span className="stage-meta">{meta}</span> : null}
            </div>
          );
        })}
      </div>

      {liveProviders.length > 0 && (
        <div className="provider-strip">
          {liveProviders.map((p) => {
            const err = p.status === "error";
            const warn = Boolean(p.rate_limited) && !err ? true : err && Boolean(p.rate_limited);
            return (
              <span
                key={p.name}
                className={cx("provider-pill", err && "err", warn && "warn")}
                title={p.error || p.label}
              >
                <span
                  style={{
                    width: 6,
                    height: 6,
                    borderRadius: 99,
                    background: p.status === "started" ? "var(--cyan)" : err ? "var(--coral)" : p.rate_limited ? "var(--amber)" : "var(--green)",
                    flexShrink: 0,
                  }}
                />
                {p.label}
                {p.status === "started" ? (
                  <span style={{ opacity: 0.7 }}>…</span>
                ) : err ? (
                  <span style={{ opacity: 0.85 }}>{p.rate_limited ? "429" : "ERR"}</span>
                ) : (
                  <span style={{ color: "#cfe0ee" }}>{p.count ?? 0}</span>
                )}
              </span>
            );
          })}
        </div>
      )}
    </div>
  );
}

export default function SearchBar() {
  const locale = useAtlas((s) => s.uiLocale);
  const searchStatus = useAtlas((s) => s.searchStatus);
  const countries = useAtlas((s) => s.countries);
  const parsedQuery = useAtlas((s) => s.parsedQuery);
  const [value, setValue] = useState("");
  const [focused, setFocused] = useState(false);
  const [activeIdx, setActiveIdx] = useState(-1);
  const inputRef = useRef<HTMLInputElement>(null);
  const rootRef = useRef<HTMLDivElement>(null);
  const searching = searchStatus === "searching";
  const t = (key: string, vars?: Record<string, string | number>) => translate(locale, key, vars);

  // Reflect the active query in the field when a search starts (if the user didn't type it).
  useEffect(() => {
    if (parsedQuery?.query && searchStatus === "searching") {
      setValue((prev) => (prev.trim() ? prev : parsedQuery.query));
    }
  }, [parsedQuery?.query, searchStatus]);

  // Global shortcut + focus events.
  useEffect(() => {
    const focus = () => {
      inputRef.current?.focus();
      inputRef.current?.select();
    };
    const onKey = (e: KeyboardEvent) => {
      const target = e.target as HTMLElement | null;
      const typing = target && (target.tagName === "INPUT" || target.tagName === "TEXTAREA" || target.isContentEditable);
      if ((e.key === "k" && (e.metaKey || e.ctrlKey)) || (e.key === "/" && !typing)) {
        e.preventDefault();
        focus();
      }
    };
    const onCustom = () => focus();
    window.addEventListener("keydown", onKey);
    window.addEventListener("atlas:focus-search", onCustom as EventListener);
    return () => {
      window.removeEventListener("keydown", onKey);
      window.removeEventListener("atlas:focus-search", onCustom as EventListener);
    };
  }, []);

  // Close suggestions on outside pointer press.
  useEffect(() => {
    const onDown = (e: PointerEvent) => {
      if (rootRef.current && !rootRef.current.contains(e.target as Node)) setFocused(false);
    };
    window.addEventListener("pointerdown", onDown);
    return () => window.removeEventListener("pointerdown", onDown);
  }, []);

  const examples = useMemo(() => EXAMPLE_KEYS.map((k) => ({ key: k, text: t(k) })), [locale]);
  const filteredExamples = useMemo(() => {
    const q = value.trim().toLowerCase();
    if (!q) return examples;
    const hit = examples.filter((ex) => ex.text.toLowerCase().includes(q) || q.split(/\s+/).some((w) => w.length > 2 && ex.text.toLowerCase().includes(w)));
    return hit.length ? hit : examples;
  }, [examples, value]);

  const countryMatches = useMemo(() => {
    const q = value.trim().toLowerCase();
    if (q.length < 2) return [];
    const norm = (s: string) => s.toLowerCase().normalize("NFKD").replace(/[\u0300-\u036f]/g, "");
    const nq = norm(q);
    const out = [];
    for (const c of countries) {
      const names = [c.name, c.official_name || "", ...Object.values(c.translations || {}), c.capital || ""];
      if (names.some((n) => n && norm(n).includes(nq))) {
        out.push(c);
        if (out.length >= 4) break;
      }
    }
    return out;
  }, [countries, value]);

  const submit = (query: string) => {
    const q = query.trim();
    if (!q || searching) return;
    setFocused(false);
    inputRef.current?.blur();
    setValue(q);
    void controller.submitQuery(q);
  };

  const onKeyDown = (e: React.KeyboardEvent<HTMLInputElement>) => {
    if (e.key === "Escape") {
      e.preventDefault();
      setFocused(false);
      inputRef.current?.blur();
      return;
    }
    if (e.key === "ArrowDown" && !searching) {
      e.preventDefault();
      setActiveIdx((i) => Math.min(i + 1, filteredExamples.length - 1));
    } else if (e.key === "ArrowUp" && !searching) {
      e.preventDefault();
      setActiveIdx((i) => Math.max(i - 1, -1));
    } else if (e.key === "Enter" && activeIdx >= 0 && !searching && filteredExamples[activeIdx]) {
      e.preventDefault();
      setValue(filteredExamples[activeIdx].text);
      submit(filteredExamples[activeIdx].text);
    }
  };

  const showSuggestions = focused && !searching;
  const showPipeline = searching;
  const open = showSuggestions || showPipeline;

  return (
    <div className="search-wrap" ref={rootRef}>
      <form
        className={cx("search-shell", open && "active")}
        role="search"
        onSubmit={(e) => {
          e.preventDefault();
          submit(value);
        }}
      >
        <Search className="search-icon" size={17} strokeWidth={2.1} aria-hidden="true" />
        <input
          ref={inputRef}
          className="search-input"
          type="text"
          value={value}
          onChange={(e) => {
            setValue(e.target.value);
            setActiveIdx(-1);
          }}
          onFocus={() => setFocused(true)}
          onKeyDown={onKeyDown}
          placeholder={t("search.placeholder")}
          aria-label={t("search.label")}
          autoComplete="off"
          spellCheck={false}
          enterKeyHint="search"
          data-testid="search-input"
        />
        {searching ? (
          <button
            type="button"
            className="search-cancel"
            onClick={() => void controller.cancelSearch()}
            aria-label={t("search.cancel")}
            title={t("search.cancel")}
          >
            <X size={15} />
          </button>
        ) : (
          <kbd className="search-kbd" aria-hidden="true">
            {t("search.shortcut")}
          </kbd>
        )}
        <button type="submit" className="search-submit" disabled={searching} aria-label={t("search.submit")}>
          <Search size={13} strokeWidth={2.4} aria-hidden="true" />
          <span>{searching ? t("search.searching") : t("search.submit")}</span>
        </button>
      </form>

      <AnimatePresence>
        {open && (
          <motion.div
            className="search-popover"
            initial={{ opacity: 0, y: -6, scale: 0.99 }}
            animate={{ opacity: 1, y: 0, scale: 1 }}
            exit={{ opacity: 0, y: -4, scale: 0.99 }}
            transition={{ duration: 0.18, ease: [0.22, 1, 0.36, 1] }}
            data-testid="search-popover"
          >
            {showPipeline ? (
              <PipelinePanel />
            ) : (
              <>
                <div className="suggestion-eyebrow">{t("search.suggestions")}</div>
                <div role="listbox" aria-label={t("search.suggestions")}>
                  {countryMatches.length > 0 && (
                    <>
                      {countryMatches.map((c) => (
                        <button
                          key={c.code}
                          type="button"
                          role="option"
                          aria-selected={false}
                          className="suggestion-item"
                          onMouseDown={(e) => e.preventDefault()}
                          onClick={() => {
                            setFocused(false);
                            inputRef.current?.blur();
                            setValue("");
                            void controller.selectCountry(c.code);
                          }}
                        >
                          <Flag code={c.code} emoji={c.flag} size={19} />
                          <span style={{ flex: 1 }}>{localizedCountryName(c, locale)}</span>
                          <MapPin size={12} style={{ color: "var(--faint)" }} aria-hidden="true" />
                        </button>
                      ))}
                    </>
                  )}
                  {filteredExamples.map((ex, i) => (
                    <button
                      key={ex.key}
                      type="button"
                      role="option"
                      aria-selected={activeIdx === i}
                      className="suggestion-item"
                      style={activeIdx === i ? { background: "rgba(67,217,255,0.08)", color: "#fff" } : undefined}
                      onMouseDown={(e) => e.preventDefault()}
                      onMouseEnter={() => setActiveIdx(i)}
                      onClick={() => {
                        setValue(ex.text);
                        submit(ex.text);
                      }}
                    >
                      <Search size={12} style={{ color: "var(--cyan)", opacity: 0.7, flexShrink: 0 }} aria-hidden="true" />
                      <span style={{ flex: 1 }}>{ex.text}</span>
                    </button>
                  ))}
                </div>
                <div className="suggestion-eyebrow" style={{ borderTop: "1px solid rgba(148,163,184,0.1)", paddingTop: 7, paddingBottom: 8 }}>
                  {t("search.hint")}
                </div>
              </>
            )}
          </motion.div>
        )}
      </AnimatePresence>
    </div>
  );
}
