export type UiLocale = "en" | "fr" | "ar";
export type DateRange = "now" | "today" | "yesterday" | "last_7_days" | "last_30_days";
export type SortMode = "importance" | "recency";
export type Precision = "venue" | "district" | "city" | "region" | "country" | "none";

export interface CityLocation {
  id: string;
  name: string;
  admin1?: string | null;
  country_code: string;
  latitude: number;
  longitude: number;
  precision: string;
  confidence?: number;
  timezone?: string | null;
  geoname_id?: number | null;
}

export interface ParsedQuery {
  query: string;
  country: string | null;
  country_name: string | null;
  region: string | null;
  region_name: string | null;
  city: string | null;
  city_location: CityLocation | null;
  target_type: "country" | "city" | "region" | "global";
  date_range: DateRange | string;
  date_start: string;
  date_end: string;
  timezone: string;
  local_time: string;
  categories: string[];
  sort: SortMode;
  language: string;
  output_language: string;
  limit: number;
  keywords: string[];
  is_global: boolean;
  is_breaking: boolean;
}

export interface StoryLocation {
  id: string;
  name: string;
  admin1?: string | null;
  country_code: string;
  latitude: number;
  longitude: number;
  precision: Precision | string;
  confidence: number;
  timezone?: string | null;
  geoname_id?: number | null;
  population?: number | null;
  source?: string;
  city?: string | null;
  evidence?: {
    matched_text?: string;
    field?: string;
    context?: string;
    rule?: string;
    mention_count?: number;
    explicit_country_context?: string | null;
    context_note?: string;
  };
  reference_note?: string;
}

export interface AiSummary {
  neutral_summary: string | null;
  reported_facts: string[];
  inferred_context: string[];
  method: "llm" | "extractive" | "headline_only" | string;
  model: string | null;
  generated_at: string;
  labels: { reported_facts: string; inferred_context: string };
  disclaimer: string;
}

export interface IndependentSource {
  name: string;
  domain: string;
  title?: string;
  url?: string;
  published_at?: string | null;
  language?: string;
  provider?: string;
  tier?: number;
  official?: boolean;
  article_id?: string;
  state_affiliated?: boolean;
  tier_label?: string;
}

export interface RankingBreakdown {
  methodology_version: string;
  importance_score: number;
  components: Record<string, number>;
  weights: Record<string, number>;
  weighted: Record<string, number>;
  notes: Record<string, unknown>;
}

export interface Story {
  id: string;
  title: string;
  original_title: string;
  language: string;
  category: string;
  category_name: string;
  tags: string[];
  summary: string | null;
  ai_summary: AiSummary | null;
  summary_method?: string;
  source_name: string;
  source_url: string;
  source_domain?: string;
  image_url?: string | null;
  published_at: string;
  updated_at?: string | null;
  latest_published_at?: string | null;
  event_at?: string | null;
  retrieved_at: string;
  country_code?: string | null;
  country_name?: string | null;
  location: StoryLocation | null;
  location_basis?: string | null;
  precision_label?: string;
  importance_score: number;
  importance_breakdown?: RankingBreakdown | null;
  corroboration_count: number;
  source_count: number;
  independent_sources: IndependentSource[];
  verification_status: "corroborated" | "official_source" | "unverified" | string;
  verification_limitations: string[];
  providers: string[];
  is_demo: boolean;
  published_at_missing?: boolean;
}

export interface LocationStat {
  location_id: string;
  name: string;
  country_code?: string | null;
  admin1?: string | null;
  latitude?: number | null;
  longitude?: number | null;
  precision?: string;
  story_count: number;
}

export interface CategoryStat {
  key: string;
  name: string;
  count: number;
}

export interface SourceStat {
  name: string;
  domain: string;
  story_count: number;
  tier: number;
  official: boolean;
}

export interface SearchStatistics {
  total_stories: number;
  located_stories: number;
  unlocated_stories: number;
  located_percentage: number;
  city_precision_stories: number;
  region_precision_stories: number;
  country_precision_stories: number;
  raw_articles: number;
  unique_articles: number;
  duplicates_removed: number;
  articles_returned_by_providers?: number;
  date_filtered_out?: number;
  scope_filtered_out?: number;
  category_filtered_out?: number;
  total_articles?: number;
  distinct_articles?: number;
  source_count: number;
  sources: SourceStat[];
  source_diversity: { distinct_domains: number; top_source_share: number };
  top_categories: CategoryStat[];
  categories: CategoryStat[];
  top_locations: LocationStat[];
  languages: { language: string; count: number }[];
  countries: { country_code: string; count: number }[];
  precision_distribution: { precision: string; label: string; count: number }[];
  verification: {
    corroborated_stories: number;
    official_source_stories: number;
    unverified_stories: number;
    status_counts: Record<string, number>;
  };
  corroborated_stories: number;
  single_source_stories: number;
  latest_update?: string | null;
  earliest_timestamp?: string | null;
}

export interface TimelinePoint {
  start: string;
  end: string;
  count: number;
  located: number;
  story_ids: string[];
}

export interface TimelineData {
  granularity: string;
  bucket_seconds: number;
  start: string;
  end: string;
  window_start?: string;
  window_end?: string;
  timezone: string;
  total_stories?: number;
  points: TimelinePoint[];
}

export interface Brief {
  text: string;
  method: string;
  basis: string;
  ai_used_for_story_summaries: boolean;
  model: string | null;
  generated_at: string;
  is_demo: boolean;
}

export interface ProviderSummary {
  name: string;
  label: string;
  kind: string;
  ok: boolean;
  count: number;
  error: string | null;
  latency_ms: number;
  requests: number;
  cache_hit: boolean;
  rate_limited: boolean;
  detail?: Record<string, unknown>;
}

export interface SearchResult {
  search_id: string;
  query: string;
  parsed_query: ParsedQuery;
  status: string;
  generated_at: string;
  served_at?: string;
  duration_ms: number;
  is_demo: boolean;
  cached: boolean;
  stories: Story[];
  unlocated_stories: Story[];
  statistics: SearchStatistics;
  timeline: TimelineData;
  brief: Brief;
  providers: ProviderSummary[];
  synthesis: {
    method: "llm" | "extractive" | string;
    model: string | null;
    stories_synthesized: number;
    stories_total: number;
    note: string;
    disclaimer: string;
  };
  diagnostics?: Record<string, unknown>;
  limits?: Record<string, number>;
  methodology?: Record<string, unknown>;
  disclaimer: string;
}

export interface Health {
  status: string;
  app: string;
  version: string;
  environment: string;
  time_utc: string;
  started_at: string;
  demo_mode: boolean;
  capabilities: {
    database: { backend: string; connected: boolean };
    cache: { backend: string; connected: boolean };
    llm: { configured: boolean; model: string | null; synthesis_mode: string };
    geocoder: { primary: string; remote: string; gazetteer: { loaded: boolean; cities?: number; admin1_regions?: number; aliases?: number } };
    realtime: string;
    providers_enabled: string[];
  };
}

export interface Country {
  code: string;
  name: string;
  official_name?: string;
  translations: Record<string, string>;
  capital?: string | null;
  centroid: [number, number];
  latlng: [number, number];
  region?: string;
  subregion?: string;
  macro_region?: string;
  timezone: string;
  flag: string;
  languages: string[];
  language_codes: string[];
  news_languages: string[];
  population: number;
  area: number;
  borders: string[];
  story_count?: number;
  latest_story_at?: string | null;
}

export interface RegionInfo {
  key: string;
  name: string;
  center: [number, number];
  zoom: number;
  country_count: number;
  story_count: number;
}

export interface CountriesResponse {
  count: number;
  countries: Country[];
  regions: RegionInfo[];
  generated_at: string;
}

export interface ProviderStatus {
  providers: {
    name: string;
    label: string;
    kind: string;
    enabled: boolean;
    description?: string;
    healthy?: boolean | null;
    requires_key?: boolean;
    configured?: boolean;
    stats: {
      runs: number;
      successes: number;
      failures: number;
      articles_total: number;
      requests_total: number;
      last_run_at: string | null;
      last_success_at: string | null;
      last_error: string | null;
      last_latency_ms: number | null;
      last_articles: number | null;
      consecutive_failures: number;
      rate_limited: boolean;
    };
  }[];
  llm: {
    enabled: boolean;
    provider: string;
    model: string | null;
    base_url: string | null;
    mode: string;
    note: string;
  };
  geocoder: Record<string, unknown>;
  cache: { backend: string; hits: number; misses: number };
  demo_mode: boolean;
  orchestrator?: { active_searches: number; recent_channels: number };
  generated_at?: string;
}

export interface StoryDetailResponse {
  story: Story;
  related_stories: Story[];
  map_preview: {
    latitude: number | null;
    longitude: number | null;
    precision: string | null;
    precision_label: string;
    confidence: number | null;
    name: string | null;
    country_code: string | null;
    reference_note?: string | null;
  };
  source_count: number;
  corroboration_count: number;
  methodology: Record<string, unknown>;
}

export interface StorySourceArticle {
  id: string;
  title: string;
  source_name: string;
  source_domain: string;
  source_url: string;
  published_at: string | null;
  published_at_missing: boolean;
  updated_at: string | null;
  retrieved_at: string | null;
  language: string;
  provider: string;
  summary: string | null;
  is_primary: boolean;
  image_url?: string | null;
  enrichment?: Record<string, unknown> | null;
}

export interface StorySourcesResponse {
  story_id: string;
  title: string;
  independent_source_count: number;
  independent_sources: IndependentSource[];
  articles: StorySourceArticle[];
  attribution_note: string;
  verification_status: string;
  verification_limitations: string[];
  total_articles: number;
}

export interface LocationNewsResponse {
  location: Record<string, unknown>;
  date_range: string;
  window: { start: string; end: string; timezone: string };
  count: number;
  stories: Story[];
  statistics: SearchStatistics;
  timeline: TimelineData;
  is_demo: boolean;
}

export interface SearchStarted {
  search_id: string;
  query: string;
  parsed_query: ParsedQuery;
  stream_url: string;
  status: string;
}

export type PipelineStageKey =
  | "query_parsed"
  | "providers"
  | "deduplicate"
  | "extract_locations"
  | "geocode"
  | "cluster_rank"
  | "synthesize"
  | "complete";

export interface PipelineEvent {
  id: number;
  event: string;
  data: Record<string, unknown>;
  receivedAt: number;
}

export interface ProviderLive {
  name: string;
  label: string;
  kind: string;
  status: "started" | "done" | "error";
  count?: number;
  latency_ms?: number;
  error?: string | null;
  cache_hit?: boolean;
  rate_limited?: boolean;
}
