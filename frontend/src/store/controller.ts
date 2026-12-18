"use client";

import { api, ApiError, streamSearch, type SseEvent } from "@/lib/api";
import { buildContextQuery } from "@/lib/format";
import { categoryDisplayName, isUiLocale, translate } from "@/lib/i18n";
import type {
  Country,
  LocationNewsResponse,
  ParsedQuery,
  PipelineEvent,
  ProviderLive,
  SearchResult,
  Story,
  StoryDetailResponse,
  StoryLocation,
  StorySourcesResponse,
  UiLocale,
} from "@/lib/types";
import { useAtlas, type FlyTarget, type MobileSheet, type TimelineFilter } from "./useAtlas";

// ── module-level transient state (single browser session) ─────────────────────
let bootPromise: Promise<void> | null = null;
let searchAbort: AbortController | null = null;
let searchToken = 0;
let detailAbort: AbortController | null = null;
let playbackTimer: ReturnType<typeof setInterval> | null = null;
let toastTimer: ReturnType<typeof setTimeout> | null = null;
let flyNonce = 0;
let lastQuery: string | null = null;
let lastParams: { category?: string | null; timeRange?: string; locale?: UiLocale } | null = null;

const INITIAL_GLOBAL = "Top 30 news around the world this week";

function setState(partial: Partial<ReturnType<typeof useAtlas.getState>>) {
  useAtlas.setState(partial as never);
}

function fly(target: DistributiveOmit<FlyTarget, "nonce">) {
  flyNonce += 1;
  setState({ flyTarget: { ...target, nonce: flyNonce } as FlyTarget });
}
type DistributiveOmit<T, K extends keyof T> = T extends unknown ? Omit<T, K> : never;

function errorMessage(err: unknown): string {
  if (err instanceof ApiError) return err.message;
  if (err instanceof Error) return err.message;
  return String(err);
}

function applyDocumentLocale(locale: UiLocale) {
  try {
    document.documentElement.lang = locale;
    document.documentElement.dir = locale === "ar" ? "rtl" : "ltr";
  } catch {
    // ignore (SSR / tests)
  }
}

// ── boot ──────────────────────────────────────────────────────────────────────
async function boot(): Promise<void> {
  if (bootPromise) return bootPromise;
  const state = useAtlas.getState();
  if (state.booted) return;
  bootPromise = (async () => {
    setState({ booting: true, bootError: null });
    // Restore interface language.
    try {
      const saved = window.localStorage.getItem("atlas:uiLocale");
      if (isUiLocale(saved)) {
        setState({ uiLocale: saved });
        applyDocumentLocale(saved);
      }
    } catch {
      // ignore storage restrictions
    }
    try {
      const [health, countries, providers] = await Promise.all([api.health(), api.countries(), api.providers()]);
      setState({
        health,
        countries: countries.countries,
        regions: countries.regions,
        providers,
        booted: true,
        booting: false,
      });
      const params = new URLSearchParams(window.location.search);
      const storyId = params.get("story") || params.get("s");
      if (storyId) {
        const ok = await openStoryById(storyId);
        if (!ok) {
          await runSearchQuery(INITIAL_GLOBAL);
        }
      } else {
        await runSearchQuery(INITIAL_GLOBAL);
      }
    } catch (err) {
      setState({
        booted: true,
        booting: false,
        bootError: errorMessage(err),
        searchStatus: "error",
        searchError: translate(useAtlas.getState().uiLocale, "errors.network"),
      });
    }
  })();
  return bootPromise;
}

async function refreshProviders(): Promise<void> {
  try {
    const providers = await api.providers();
    setState({ providers });
  } catch {
    // non-fatal
  }
}

// ── localized context query building ─────────────────────────────────────────
const DATE_PHRASES: Record<UiLocale, Record<string, string>> = {
  en: { now: "right now", today: "today", last_7_days: "this week", last_30_days: "this month" },
  fr: { now: "maintenant", today: "aujourd'hui", last_7_days: "cette semaine", last_30_days: "ce mois" },
  ar: { now: "الآن", today: "اليوم", last_7_days: "هذا الأسبوع", last_30_days: "هذا الشهر" },
};

function localizedCountry(country: Country | undefined | null, locale: UiLocale): string {
  if (!country) return "";
  const tr = country.translations || {};
  if (locale === "ar") return tr.ara || country.name;
  if (locale === "fr") return tr.fra || country.name;
  return country.name;
}

function buildLocalizedQuery(opts: {
  country?: Country | null;
  cityName?: string | null;
  regionKey?: string | null;
  category?: string | null;
  timeRange: string;
  locale: UiLocale;
  limit?: number;
}): string {
  const locale = opts.locale;
  const limit = opts.limit ?? 30;
  const date = DATE_PHRASES[locale][opts.timeRange] || DATE_PHRASES[locale].last_7_days;
  let place = "";
  if (opts.cityName) place = opts.cityName;
  else if (opts.country) place = localizedCountry(opts.country, locale);
  else if (opts.regionKey) {
    const rkey = `region.${opts.regionKey}`;
    const tr = translate(locale, rkey);
    place = tr === rkey ? opts.regionKey.replace(/-/g, " ") : tr;
  }
  let cat = "";
  if (opts.category && opts.category !== "all") {
    const fallback = opts.category;
    const tr = translate(locale, `cat.${opts.category}`);
    cat = tr === `cat.${opts.category}` ? fallback : tr;
  }
  if (!place) {
    // Global scope
    if (locale === "fr") return `Top ${limit} actualités${cat ? ` ${cat}` : ""} autour du monde ${date}`;
    if (locale === "ar") return `أهم ${limit} أخبار${cat ? ` ${cat}` : ""} حول العالم ${date}`;
    return `Top ${limit} ${cat ? `${cat} ` : ""}news around the world ${date}`;
  }
  if (locale === "fr") {
    const prep = opts.cityName ? "à" : "en";
    return `Top ${limit} actualités${cat ? ` ${cat}` : ""} ${prep} ${place} ${date}`;
  }
  if (locale === "ar") {
    return `أهم ${limit} أخبار${cat ? ` ${cat}` : ""} في ${place} ${date}`;
  }
  return `Top ${limit} ${cat ? `${cat} ` : ""}news in ${place} ${date}`;
}

function contextMetaFromState(): { category: string | null; timeRange: string; locale: UiLocale } {
  const s = useAtlas.getState();
  return { category: s.selectedCategory, timeRange: s.timeRange, locale: s.uiLocale };
}

// ── core search stream ────────────────────────────────────────────────────────
async function runSearchQuery(query: string, opts: { force?: boolean; silentReset?: boolean } = {}): Promise<void> {
  const token = ++searchToken;
  searchAbort?.abort();
  const abort = new AbortController();
  searchAbort = abort;
  lastQuery = query;
  stopPlayback();
  const s0 = useAtlas.getState();
  const locale = s0.uiLocale;
  setState({
    searchStatus: "searching",
    searchError: null,
    activeSearchId: null,
    result: null,
    partialStories: null,
    partialUnlocated: null,
    parsedQuery: null,
    events: [],
    liveProviders: [],
    liveRaw: 0,
    liveUnique: null,
    liveLocated: null,
    liveStories: null,
    timelineFilter: null,
    timelinePlaying: false,
    selectedStoryId: null,
    selectedStory: null,
    detail: null,
    sources: null,
    detailLoading: false,
    detailError: null,
    detailTab: "report",
    locationResult: null,
    selectedLocationId: null,
    selectedLocationName: null,
    selectedRegion: null,
    modal: null,
  });
  let started;
  try {
    started = await api.startSearch(query, { force_refresh: Boolean(opts.force) });
  } catch (err) {
    if (token !== searchToken) return;
    setState({ searchStatus: "error", searchError: errorMessage(err) });
    return;
  }
  if (token !== searchToken) return;
  const parsed = started.parsed_query;
  const cat = parsed.categories.length ? parsed.categories[0] : null;
  const targetCountry = parsed.country || null;
  // Immediately orient the globe as soon as intent is parsed (before data arrives).
  if (parsed.city_location) {
    fly({ type: "city", location: parsed.city_location });
  } else if (targetCountry) {
    fly({ type: "country", code: targetCountry });
  } else if (parsed.region) {
    fly({ type: "region", key: parsed.region });
  } else {
    fly({ type: "global" });
  }
  setState({
    activeSearchId: started.search_id,
    parsedQuery: parsed,
    selectedCountry: targetCountry,
    selectedRegion: parsed.region || null,
    selectedLocationId: parsed.city_location?.id || null,
    selectedLocationName: parsed.city || null,
    selectedCategory: cat,
    timeRange: (parsed.date_range === "now"
      ? "now"
      : parsed.date_range === "today" || parsed.date_range === "yesterday"
        ? "today"
        : parsed.date_range === "last_30_days"
          ? "last_30_days"
          : "last_7_days") as "now" | "today" | "last_7_days" | "last_30_days",
    autoRotate: parsed.target_type === "global" && !parsed.is_breaking,
  });
  lastParams = { category: cat, timeRange: useAtlas.getState().timeRange, locale };

  const onEvent = (ev: SseEvent) => {
    if (token !== searchToken) return;
    handleSearchEvent(ev, started.search_id);
  };

  try {
    await streamSearch(started.search_id, { onEvent, signal: abort.signal });
    if (abort.signal.aborted || token !== searchToken) return;
    const st = useAtlas.getState();
    if (st.searchStatus === "searching") {
      // Stream closed without a terminal event — reconcile with the status endpoint.
      try {
        const status = await api.searchStatus(started.search_id);
        if (token !== searchToken) return;
        if (status.result && status.status === "completed") finishWithResult(status.result);
        else if (status.error) failSearch(status.error);
        else failSearch(translate(useAtlas.getState().uiLocale, "errors.generic"));
      } catch (err) {
        if (token === searchToken) failSearch(errorMessage(err));
      }
    }
  } catch (err) {
    if ((err as Error).name === "AbortError" || token !== searchToken) return;
    // One reconciliation attempt before surfacing an error.
    try {
      const status = await api.searchStatus(started.search_id);
      if (token !== searchToken) return;
      if (status.result && status.status === "completed") {
        finishWithResult(status.result);
        return;
      }
    } catch {
      // ignore
    }
    if (token === searchToken) failSearch(errorMessage(err));
  }
}

function handleSearchEvent(ev: SseEvent, searchId: string) {
  const st = useAtlas.getState();
  const timestamp = Date.now();
  const d = ev.data as Record<string, unknown>;
  const entry: PipelineEvent = { id: st.events.length + 1, event: ev.event, data: d, receivedAt: timestamp };
  const events = [...st.events.slice(-79), entry];

  switch (ev.event) {
    case "search_started": {
      setState({ events, activeSearchId: searchId });
      break;
    }
    case "provider_started": {
      const p: ProviderLive = {
        name: String(d.provider || ""),
        label: String(d.label || d.provider || ""),
        kind: String(d.kind || "news"),
        status: "started",
      };
      const exists = st.liveProviders.some((x) => x.name === p.name);
      setState({ events, liveProviders: exists ? st.liveProviders : [...st.liveProviders, p] });
      break;
    }
    case "articles_received": {
      if (d.aggregate) {
        setState({ events, liveRaw: Number(d.total_raw || 0) });
      } else {
        const name = String(d.provider || "");
        const updated: ProviderLive[] = st.liveProviders.map((p) =>
          p.name === name
            ? {
                ...p,
                status: d.ok ? "done" : "error",
                count: Number(d.count || 0),
                latency_ms: Number(d.latency_ms || 0),
                error: (d.error as string | null) || null,
                cache_hit: Boolean(d.cache_hit),
                rate_limited: Boolean(d.rate_limited),
              }
            : p,
        );
        if (!updated.some((p) => p.name === name)) {
          updated.push({
            name,
            label: String(d.label || name),
            kind: "news",
            status: d.ok ? "done" : "error",
            count: Number(d.count || 0),
            latency_ms: Number(d.latency_ms || 0),
            error: (d.error as string | null) || null,
            cache_hit: Boolean(d.cache_hit),
            rate_limited: Boolean(d.rate_limited),
          });
        }
        const rawSum = updated.reduce((sum, p) => sum + (p.count || 0), 0);
        setState({ events, liveProviders: updated, liveRaw: Math.max(st.liveRaw, rawSum) });
      }
      break;
    }
    case "articles_deduplicated": {
      setState({ events, liveUnique: Number(d.unique_count || 0) });
      break;
    }
    case "locations_extracted": {
      setState({ events, liveLocated: Number(d.located || 0) });
      break;
    }
    case "geocoding_completed": {
      setState({ events });
      break;
    }
    case "stories_ranked": {
      const located = (d.stories as Story[]) || [];
      const unlocated = (d.unlocated_stories as Story[]) || [];
      setState({
        events,
        partialStories: located,
        partialUnlocated: unlocated,
        liveStories: Number(d.count || located.length + unlocated.length),
      });
      break;
    }
    case "synthesis_completed": {
      const updates = (d.updates as Array<Record<string, unknown>>) || [];
      const byId = new Map(updates.map((u) => [String(u.id), u]));
      const apply = (list: Story[] | null): Story[] | null => {
        if (!list) return list;
        return list.map((s) => {
          const u = byId.get(s.id);
          if (!u) return s;
          return {
            ...s,
            ai_summary: (u.ai_summary as Story["ai_summary"]) ?? s.ai_summary,
            event_at: (u.event_at as string | null) ?? s.event_at,
            location: (u.location as StoryLocation | null) ?? s.location,
            location_basis: (u.location_basis as string | null) ?? s.location_basis,
            importance_score: typeof u.importance_score === "number" ? u.importance_score : s.importance_score,
            verification_limitations: (u.verification_limitations as string[]) ?? s.verification_limitations,
          };
        });
      };
      setState({ events, partialStories: apply(st.partialStories), partialUnlocated: apply(st.partialUnlocated) });
      break;
    }
    case "search_completed": {
      setState({ events });
      finishWithResult(d as unknown as SearchResult);
      break;
    }
    case "search_error": {
      setState({ events });
      failSearch(String(d.error || "Search failed."));
      break;
    }
    case "search_cancelled": {
      setState({ events, searchStatus: "cancelled", timelinePlaying: false, searchError: null });
      break;
    }
    default:
      setState({ events });
  }
}

function finishWithResult(result: SearchResult) {
  const prev = useAtlas.getState();
  const parsed = result.parsed_query;
  const pendingStoryId = prev.selectedStoryId;
  const stillSearchingDetail = pendingStoryId && prev.detail === null && prev.searchStatus === "searching";
  let selectedStory = prev.selectedStory;
  if (pendingStoryId) {
    const found = [...result.stories, ...result.unlocated_stories].find((s) => s.id === pendingStoryId);
    if (found) selectedStory = found;
  }
  setState({
    result,
    partialStories: null,
    partialUnlocated: null,
    searchStatus: "complete",
    searchError: null,
    parsedQuery: parsed,
    selectedCountry: parsed.country || null,
    selectedRegion: parsed.region || null,
    selectedLocationId: parsed.city_location?.id || null,
    selectedLocationName: parsed.city || null,
    selectedCategory: parsed.categories.length ? parsed.categories[0] : null,
    timeRange: (parsed.date_range === "now"
      ? "now"
      : parsed.date_range === "today" || parsed.date_range === "yesterday"
        ? "today"
        : parsed.date_range === "last_30_days"
          ? "last_30_days"
          : "last_7_days") as "now" | "today" | "last_7_days" | "last_30_days",
    autoRotate: parsed.target_type === "global" && !parsed.is_breaking,
    timelineFilter: null,
    timelinePlaying: false,
    selectedStory: selectedStory || null,
  });
  if (stillSearchingDetail && pendingStoryId) {
    void loadStoryDetail(pendingStoryId);
  }
  // Refresh provider telemetry shortly after completion (non-blocking).
  window.setTimeout(() => void refreshProviders(), 350);
}

function failSearch(message: string) {
  const st = useAtlas.getState();
  setState({ searchStatus: "error", searchError: message, timelinePlaying: false, activeSearchId: st.activeSearchId });
}

async function cancelSearch(): Promise<void> {
  const st = useAtlas.getState();
  const id = st.activeSearchId;
  searchToken += 1;
  searchAbort?.abort();
  stopPlayback();
  if (id) {
    try {
      await api.cancelSearch(id);
    } catch {
      // ignore
    }
  }
  setState({
    searchStatus: "cancelled",
    searchError: null,
    activeSearchId: null,
    partialStories: null,
    partialUnlocated: null,
    events: [...st.events],
    timelinePlaying: false,
  });
}

async function retrySearch(): Promise<void> {
  const s = useAtlas.getState();
  const q = lastQuery || (s.parsedQuery ? buildQueryForCurrentContext({ locale: s.uiLocale }) : INITIAL_GLOBAL);
  await runSearchQuery(q, { force: true });
}

// ── context searches ──────────────────────────────────────────────────────────
function buildQueryForCurrentContext(overrides: { category?: string | null; timeRange?: string; locale?: UiLocale; countryCode?: string | null; cityName?: string | null; regionKey?: string | null } = {}): string {
  const s = useAtlas.getState();
  const locale = overrides.locale ?? s.uiLocale;
  const category = overrides.category !== undefined ? overrides.category : s.selectedCategory;
  const timeRange = overrides.timeRange ?? s.timeRange;
  const countryCode = overrides.countryCode !== undefined ? overrides.countryCode : s.selectedCountry;
  const cityName = overrides.cityName !== undefined ? overrides.cityName : s.selectedLocationId ? s.selectedLocationName : null;
  const regionKey = overrides.regionKey !== undefined ? overrides.regionKey : s.selectedRegion;
  const country = countryCode ? s.countries.find((c) => c.code === countryCode) : null;
  return buildLocalizedQuery({
    country,
    cityName: country ? cityName : null,
    regionKey: country ? null : regionKey,
    category,
    timeRange,
    locale,
    limit: 30,
  });
}

async function runContextSearch(overrides: { category?: string | null; timeRange?: string; locale?: UiLocale } = {}): Promise<void> {
  const query = buildQueryForCurrentContext(overrides);
  await runSearchQuery(query);
}

function closeDetailState() {
  detailAbort?.abort();
  const url = new URL(window.location.href);
  if (url.searchParams.has("story") || url.searchParams.has("s")) {
    url.searchParams.delete("story");
    url.searchParams.delete("s");
    window.history.replaceState({}, "", url.toString());
  }
}

async function selectCountry(code: string, opts: { force?: boolean } = {}): Promise<void> {
  const s = useAtlas.getState();
  const country = s.countries.find((c) => c.code === code);
  if (!country) return;
  const sameContext =
    s.selectedCountry === code &&
    !s.selectedLocationId &&
    !s.selectedRegion &&
    s.result?.parsed_query.target_type === "country" &&
    s.result.parsed_query.country === code &&
    s.searchStatus === "complete";
  if (sameContext && !opts.force) {
    closeDetailState();
    setState({
      selectedStoryId: null,
      selectedStory: null,
      detail: null,
      sources: null,
      detailError: null,
      detailLoading: false,
      autoRotate: false,
      timelineFilter: null,
      rightOpen: true,
    });
    fly({ type: "country", code });
    return;
  }
  closeDetailState();
  setState({
    selectedCountry: code,
    selectedRegion: null,
    selectedLocationId: null,
    selectedLocationName: null,
    selectedStoryId: null,
    selectedStory: null,
    detail: null,
    sources: null,
    detailError: null,
    detailLoading: false,
    autoRotate: false,
    timelineFilter: null,
    locationResult: null,
    rightOpen: true,
  });
  await runContextSearch({});
}

async function selectRegion(key: string): Promise<void> {
  if (key === "global") {
    await goGlobal();
    return;
  }
  closeDetailState();
  setState({
    selectedCountry: null,
    selectedRegion: key,
    selectedLocationId: null,
    selectedLocationName: null,
    selectedStoryId: null,
    selectedStory: null,
    detail: null,
    sources: null,
    detailError: null,
    detailLoading: false,
    autoRotate: false,
    timelineFilter: null,
    locationResult: null,
    rightOpen: true,
  });
  await runContextSearch({});
}

async function goGlobal(): Promise<void> {
  const s = useAtlas.getState();
  const alreadyPureGlobal = !s.selectedCountry && !s.selectedRegion && !s.selectedLocationId && !s.selectedCategory && s.timeRange === "last_7_days" && s.searchStatus === "complete" && s.result?.parsed_query.target_type === "global" && !s.selectedStoryId;
  closeDetailState();
  setState({
    selectedCountry: null,
    selectedRegion: null,
    selectedLocationId: null,
    selectedLocationName: null,
    selectedCategory: null,
    timeRange: "last_7_days",
    selectedStoryId: null,
    selectedStory: null,
    detail: null,
    sources: null,
    detailError: null,
    detailLoading: false,
    timelineFilter: null,
    locationResult: null,
    autoRotate: true,
    rightOpen: true,
  });
  if (alreadyPureGlobal) {
    fly({ type: "global" });
    return;
  }
  await runSearchQuery(INITIAL_GLOBAL);
}

async function selectCategory(category: string | null): Promise<void> {
  const next = category && category !== "all" ? category : null;
  setState({ selectedCategory: next, timelineFilter: null, selectedStoryId: null, selectedStory: null, detail: null, sources: null });
  await runContextSearch({ category: next });
}

async function setTimeRange(range: "now" | "today" | "last_7_days" | "last_30_days"): Promise<void> {
  setState({ timeRange: range, timelineFilter: null, selectedStoryId: null, selectedStory: null, detail: null, sources: null });
  await runContextSearch({ timeRange: range });
}

function selectLocationFilter(loc: { id: string; name: string; latitude?: number | null; longitude?: number | null; precision?: string; country_code?: string | null }): void {
  const s = useAtlas.getState();
  if (!s.selectedCountry) return;
  setState({
    selectedLocationId: loc.id,
    selectedLocationName: loc.name,
    selectedStoryId: null,
    selectedStory: null,
    detail: null,
    sources: null,
    autoRotate: false,
    timelineFilter: null,
    rightOpen: true,
  });
  if (typeof loc.latitude === "number" && typeof loc.longitude === "number") {
    fly({
      type: "city",
      location: {
        id: loc.id, name: loc.name, country_code: loc.country_code || s.selectedCountry,
        latitude: loc.latitude, longitude: loc.longitude, precision: loc.precision || "city",
      },
      zoom: 6.6,
    });
  } else {
    fly({ type: "country", code: s.selectedCountry });
  }
  if (window.innerWidth < 1024) {
    setState({ mobileSheet: "half" });
  }
}

async function clearLocationFilter(): Promise<void> {
  const s = useAtlas.getState();
  if (!s.selectedLocationId) return;
  const wasCityTarget = s.result?.parsed_query.target_type === "city";
  setState({ selectedLocationId: null, selectedLocationName: null, selectedStoryId: null, selectedStory: null, detail: null, sources: null });
  if (wasCityTarget) {
    await runContextSearch({});
  } else if (s.selectedCountry) {
    fly({ type: "country", code: s.selectedCountry });
  }
}

// ── story detail ──────────────────────────────────────────────────────────────
function findStoryInState(id: string): Story | null {
  const s = useAtlas.getState();
  const sources = [s.result?.stories, s.result?.unlocated_stories, s.partialStories, s.partialUnlocated, s.locationResult?.stories];
  for (const list of sources) {
    const found = list?.find((x) => x.id === id);
    if (found) return found;
  }
  return null;
}

async function loadStoryDetail(id: string, opts: { openTab?: boolean } = {}): Promise<boolean> {
  detailAbort?.abort();
  const ac = new AbortController();
  detailAbort = ac;
  setState({ detailLoading: true, detailError: null });
  try {
    const [detail, sources] = await Promise.all([api.storyDetail(id, ac.signal), api.storySources(id, ac.signal)]);
    if (ac.signal.aborted) return false;
    setState({
      detail,
      sources,
      selectedStoryId: detail.story.id,
      selectedStory: detail.story,
      detailLoading: false,
      detailError: null,
    });
    return true;
  } catch (err) {
    if (ac.signal.aborted) return false;
    setState({ detailLoading: false, detailError: errorMessage(err) });
    return false;
  }
}

async function openStory(storyOrId: Story | string): Promise<void> {
  const id = typeof storyOrId === "string" ? storyOrId : storyOrId.id;
  const story = typeof storyOrId === "string" ? findStoryInState(storyOrId) : storyOrId;
  const s = useAtlas.getState();
  detailAbort?.abort();
  setState({
    selectedStoryId: id,
    selectedStory: story || findStoryInState(id),
    detail: null,
    sources: null,
    detailTab: "report",
    detailError: null,
    autoRotate: false,
    timelinePlaying: false,
    modal: null,
    mobileSheet: window.innerWidth < 1024 ? "full" : s.mobileSheet,
  });
  const loc = story?.location || findStoryInState(id)?.location;
  if (loc) fly({ type: "story", story: story as Story });
  // If the story is part of an in-flight search, final JSON may not be persisted yet.
  if (s.searchStatus === "searching" && !s.result) {
    setState({ detailLoading: true });
    return;
  }
  await loadStoryDetail(id);
}

async function openStoryById(id: string): Promise<boolean> {
  detailAbort?.abort();
  const ac = new AbortController();
  detailAbort = ac;
  setState({
    selectedStoryId: id,
    selectedStory: null,
    detail: null,
    sources: null,
    detailLoading: true,
    detailError: null,
    detailTab: "report",
    autoRotate: false,
    selectedCountry: null,
    selectedRegion: null,
    selectedLocationId: null,
    selectedLocationName: null,
    rightOpen: true,
  });
  try {
    const [detail, sources] = await Promise.all([api.storyDetail(id, ac.signal), api.storySources(id, ac.signal)]);
    if (ac.signal.aborted) return false;
    setState({
      detail,
      sources,
      selectedStoryId: detail.story.id,
      selectedStory: detail.story,
      detailLoading: false,
      selectedCountry: detail.story.country_code || null,
      selectedLocationId: detail.story.location?.id || null,
      selectedLocationName: detail.story.location?.name || null,
    });
    if (detail.story.location) fly({ type: "story", story: detail.story });
    return true;
  } catch (err) {
    if (!ac.signal.aborted) {
      setState({ detailLoading: false, detailError: errorMessage(err) });
    }
    return false;
  }
}

function closeStory(): void {
  const s = useAtlas.getState();
  closeDetailState();
  detailAbort?.abort();
  const standalone = !s.result;
  setState({
    selectedStoryId: null,
    selectedStory: null,
    detail: null,
    sources: null,
    detailError: null,
    detailLoading: false,
    detailTab: "report",
  });
  if (standalone) {
    void goGlobal();
    return;
  }
  // Return the camera to the active geographic context.
  if (s.selectedLocationId && s.selectedLocationName) {
    const city = s.parsedQuery?.city_location;
    const fromCountryChip = s.result?.stories.find((st) => st.location?.id === s.selectedLocationId)?.location;
    const loc = city || fromCountryChip;
    if (loc) fly({ type: "city", location: loc, zoom: 6.4 });
    else if (s.selectedCountry) fly({ type: "country", code: s.selectedCountry });
  } else if (s.selectedCountry) {
    fly({ type: "country", code: s.selectedCountry });
  } else if (s.selectedRegion) {
    fly({ type: "region", key: s.selectedRegion });
  } else {
    fly({ type: "global" });
  }
}

async function shareStory(): Promise<void> {
  const s = useAtlas.getState();
  const id = s.selectedStoryId;
  if (!id) return;
  const locale = s.uiLocale;
  try {
    const url = new URL(window.location.href);
    url.searchParams.set("story", id);
    url.searchParams.delete("s");
    const shareUrl = url.toString();
    const title = s.selectedStory?.title || "ATLAS PULSE story";
    if (typeof navigator !== "undefined" && typeof navigator.share === "function" && window.matchMedia("(pointer: coarse)").matches) {
      await navigator.share({ title, url: shareUrl, text: title });
      return;
    }
    await navigator.clipboard.writeText(shareUrl);
    showToast(translate(locale, "story.shareCopied"), "success");
  } catch {
    showToast(translate(locale, "story.shareFailed"), "error");
  }
}

function showToast(message: string, tone: "info" | "error" | "success" = "info") {
  const id = Date.now();
  setState({ toast: { id, message, tone } });
  if (toastTimer) clearTimeout(toastTimer);
  toastTimer = setTimeout(() => {
    if (useAtlas.getState().toast?.id === id) setState({ toast: null });
  }, 3200);
}

// ── timeline playback ────────────────────────────────────────────────────────
function stopPlayback() {
  if (playbackTimer) {
    clearInterval(playbackTimer);
    playbackTimer = null;
  }
}

function setTimelineFilter(filter: TimelineFilter): void {
  stopPlayback();
  setState({ timelineFilter: filter, timelinePlaying: false });
}

function togglePlayback(): void {
  const s = useAtlas.getState();
  if (s.timelinePlaying) {
    stopPlayback();
    setState({ timelinePlaying: false });
    return;
  }
  const points = s.result?.timeline?.points || [];
  if (!points.length) return;
  stopPlayback();
  setState({ timelinePlaying: true, timelineFilter: { mode: "upto", index: 0 }, selectedStoryId: null, selectedStory: null, detail: null, sources: null, autoRotate: false });
  let idx = 0;
  playbackTimer = setInterval(() => {
    const cur = useAtlas.getState();
    const pts = cur.result?.timeline?.points || [];
    if (!cur.timelinePlaying || !pts.length) {
      stopPlayback();
      return;
    }
    if (idx >= pts.length - 1) {
      stopPlayback();
      setState({ timelinePlaying: false });
      return;
    }
    idx += 1;
    setState({ timelineFilter: { mode: "upto", index: idx } });
  }, 780);
}

// ── map layer toggles ────────────────────────────────────────────────────────
function toggleAutoRotate(): void {
  setState({ autoRotate: !useAtlas.getState().autoRotate });
}
function toggleGraticule(): void {
  setState({ graticule: !useAtlas.getState().graticule });
}
function toggleLabels(): void {
  setState({ labels: !useAtlas.getState().labels });
}
function toggleProjection(): void {
  const next = useAtlas.getState().projection === "globe" ? "mercator" : "globe";
  setState({ projection: next });
  if (next === "globe") {
    // Reflect the current context when returning to the globe.
    const s = useAtlas.getState();
    if (s.selectedCountry) fly({ type: "country", code: s.selectedCountry });
    else if (s.selectedRegion) fly({ type: "region", key: s.selectedRegion });
    else fly({ type: "global" });
  }
}
function resetView(): void {
  const s = useAtlas.getState();
  if (s.selectedCountry || s.selectedRegion || s.selectedLocationId || s.selectedStoryId) {
    void goGlobal();
  } else {
    fly({ type: "global" });
  }
}

function flyToPlace(loc: { id: string; name: string; latitude: number; longitude: number; precision?: string; country_code?: string | null }, zoom?: number): void {
  if (typeof loc.latitude !== "number" || typeof loc.longitude !== "number") return;
  setState({ autoRotate: false, timelinePlaying: false });
  fly({
    type: "city",
    location: {
      id: loc.id,
      name: loc.name,
      country_code: loc.country_code || "",
      latitude: loc.latitude,
      longitude: loc.longitude,
      precision: loc.precision || "city",
    },
    zoom: zoom ?? 5.8,
  });
}

function setUiLocale(locale: UiLocale): void {
  if (!isUiLocale(locale)) return;
  setState({ uiLocale: locale, modal: null });
  applyDocumentLocale(locale);
  try {
    window.localStorage.setItem("atlas:uiLocale", locale);
  } catch {
    // ignore
  }
}

export const controller = {
  boot,
  refreshProviders,
  runSearchQuery,
  submitQuery: (query: string) => runSearchQuery(query),
  retrySearch,
  cancelSearch,
  selectCountry,
  selectRegion,
  goGlobal,
  selectCategory,
  setTimeRange,
  selectLocationFilter,
  clearLocationFilter,
  openStory,
  openStoryById,
  closeStory,
  shareStory,
  setTimelineFilter,
  togglePlayback,
  toggleAutoRotate,
  toggleGraticule,
  toggleLabels,
  toggleProjection,
  resetView,
  flyToPlace,
  setUiLocale,
  showToast,
};
