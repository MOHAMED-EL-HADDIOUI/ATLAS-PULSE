# ATLAS PULSE — Architecture

## 1. System overview

ATLAS PULSE is a two-tier application with a strict separation between domain logic, providers,
API transport and infrastructure.

```
Browser (Next.js / React 19 / TypeScript)
  │  REST (JSON)  +  SSE over fetch-streaming
  ▼
FastAPI application
  ├─ api/routes.py            thin HTTP/SSE layer, validation, DB-backed reads
  ├─ services/orchestrator.py search orchestration, SSE bus, persistence
  ├─ providers/*              pluggable NewsProvider adapters
  ├─ registry/*               countries, feed registry, gazetteer
  ├─ services/*               pure domain logic (parser, dedup, locations, ranking, AI, stats)
  ├─ models.py / database.py  SQLAlchemy 2 async ORM (SQLite dev, PostgreSQL + PostGIS prod)
  └─ cache.py                 Redis or in-process cache
```

Key design rules:

- **Provider independence.** No route, service or UI component depends on one news provider or one
  AI model. `NewsProvider` is a small ABC; the orchestrator fans out to whatever
  `active_providers(parsed, settings)` returns and degrades gracefully if any provider fails,
  rate-limits or times out.
- **No fabricated data.** Domain services compute locations, ranking, statistics and timeline from
  retrieved evidence only. Where evidence is missing, the result is `null` / "unlocated" rather than
  a guess.
- **Model calls are optional and bounded.** The LLM client is an OpenAI-compatible JSON-mode
  wrapper that is only invoked for the top-ranked stories and for validated extraction of
  excerpt-less discovery articles. Without configuration the pipeline is fully deterministic.
- **Everything streamed is persisted.** Each search is stored (`searches`, `stories`, `articles`,
  `locations`, `provider_runs`) so the SSE stream can replay from the database after a restart and
  REST endpoints (`/api/news/{id}`, `/api/countries/{code}/statistics`, …) can serve stored
  intelligence without re-querying providers.

## 2. Request lifecycle

1. **`POST /api/news/search`** parses the natural-language query (`query_parser.parse_query`),
   creates an in-process channel in `SearchEventBus`, stores a queued `Search` row and starts the
   pipeline as an `asyncio.Task`. It immediately returns `202` with `search_id`, `parsed_query` and
   `stream_url` so the UI can begin its camera fly-to before any article arrives.
2. **`GET /api/news/search/{id}/stream`** streams SSE events from the bus with replay (events
   published before the client connected are delivered first), heartbeats every ~10 s, and a final
   terminal event (`search_completed`, `search_error`, `search_cancelled`).
3. **Pipeline** (see `SearchOrchestrator._run_search`):
   - Result cache check (canonical query + provider set) → cached replay finishes quickly.
   - **Retrieve** — providers run concurrently with per-provider timeouts (`gdelt 15s`, `rss 18s`,
     `official 14s`, `commercial 14s`, `demo 5s`) and their own internal rate-limits, retries and
     caches. `articles_received` fires per provider and as an aggregate.
   - **Normalize & filter** — HTML cleanup, language detection/correction, category classifier
     (feed focus + multilingual keyword regexes), date-window filtering in the target local
     timezone, scope filtering (`in_query_scope`), source profile (tier, official).
   - **Deduplicate** — canonical URLs (tracking parameters removed) and near-identical same-domain
     copies merged (`dedup.deduplicate_articles`), keeping the most complete record.
   - **Metadata enrichment** (live mode) — SSRF-safe OpenGraph/meta-description reader for a
     bounded number of excerpt-less discovery articles (`services/metadata.py`).
   - **Location extraction** — deterministic gazetteer pipeline (`location_extractor`), optional
     LLM attempts for discovery articles with no deterministic location, validated against the text
     and geocoded via `Geocoder` (gazetteer → optional cached Nominatim).
   - **Cluster & rank** — conservative same-event clustering (`dedup.cluster_articles`),
     independent-source aggregation, `ranking.score_story` with documented weights.
   - **Synthesize** — extractive fallback or selective LLM synthesis for top stories
     (`summarizer`), then statistics, adaptive timeline (`stats.py`) and a metadata brief.
   - **Persist & publish** — one transaction writes locations, stories, articles and the final
     search row; `search_completed` carries the full result payload.
4. **Cancellation** — `DELETE /api/news/search/{id}` sets the channel's cancel event; providers are
   cancelled and `search_cancelled` is published. The frontend aborts its fetch stream too.

## 3. Backend modules

| Module | Responsibility |
|--------|----------------|
| `app/config.py` | Pydantic settings (env / `.env`), DB URL normalisation, LLM/commercial flags |
| `app/database.py` | Async engine/session, SQLite pragmas, `create_all`, PostGIS extension, GiST + FTS indexes on PostgreSQL |
| `app/models.py` | `Search`, `Location`, `Story`, `Article`, `ProviderRun`; UTC-normalising datetime type |
| `app/cache.py` | `InMemoryCache` (TTL, prefix delete) and `RedisCache` with 1.5 s connect fallback |
| `app/text.py` | HTML cleaning, Arabic normalisation, language detection, URL canonicalisation, similarity, sentence splitting, UTC helpers |
| `app/registry/catalog.py` | Country loader, macro regions & sub-regions, category definitions with multilingual keywords |
| `app/registry/feeds.py` | Feed registry (160 validated feeds), scope-aware `select_feeds`, source tier profiles |
| `app/registry/gazetteer.py` | GeoNames cities15000 + admin-1 index, alias expansion (Latin & Arabic, proclitics, definite articles), blocking rules, location builders |
| `app/providers/base.py` | `NormalizedArticle`, `ProviderResult`, `ProviderContext`, `NewsProvider` ABC, `ProviderStatusTracker` |
| `app/providers/gdelt.py` | GDELT DOC 2.0 ArtList adapter: multilingual queries, throttle, 429 cooldown, hints |
| `app/providers/rss.py` / `official.py` | Concurrent RSS/Atom ingestion via feedparser (thread pool), date/image/excerpt handling, caching |
| `app/providers/commercial.py` | Optional NewsAPI-compatible adapter |
| `app/providers/demo.py` | Clearly labelled demo-sample records, only active when `DEMO_MODE=true` |
| `app/services/query_parser.py` | Deterministic EN/FR/AR intent parsing and local-timezone date windows |
| `app/services/classifier.py` | 17-category multilingual keyword classifier |
| `app/services/dedup.py` | URL/near-duplicate merging, clustering, independent-source aggregation |
| `app/services/location_extractor.py` | Evidence-based location resolution, ambiguity rules, venue upgrade, LLM validation |
| `app/services/geocoder.py` | Offline gazetteer lookup + rate-limited cached Nominatim remote lookup |
| `app/services/ranking.py` | Importance index, relevance/recency/corroboration/source/geographic components, verification labels & limitations |
| `app/services/llm.py` | OpenAI-compatible chat-completions JSON client with graceful fallback |
| `app/services/summarizer.py` | Extractive summaries, AI summary shaping, metadata brief |
| `app/services/stats.py` | Adaptive timeline buckets and full statistics payload |
| `app/services/persistence.py` | Transactional upsert of searches, stories, articles, locations; compact SSE storage |
| `app/services/orchestrator.py` | Pipeline, SSE event bus, caching, cancellation, persistence |
| `app/api/routes.py` | REST + SSE routes, DB-backed reads & aggregations |
| `app/main.py` | Lifespan (DB init, state creation, gazetteer warm-up, optional prewarm), CORS, request-ID & timing middleware, error handler |

## 4. Geographic data model

- **Countries** (`backend/app/data/countries.json`, built from mledoze/countries + Natural Earth):
  245 entries with ISO codes, multilingual names, capital, latlng, centroid, macro region,
  languages, timezone (with overrides), flag, population, area and borders.
- **Boundaries** (`frontend/public/geo/world-countries.geo.json`): 234 merged country features
  from Natural Earth 1:50m administrative-0 countries, rounded coordinates, `id` = ISO-3166 alpha-2,
  names in EN/FR/AR and an approximate `_area` used for label placement priority.
- **Gazetteer cache** (`backend/app/data/gazetteer_cache.pkl.gz`): ~34 000 cities (§ GeoNames
  cities15000) and ~3 850 admin-1 regions with ~233 000 aliases, plus Arabic normalised variants.
  Loaded once per process (≈1 s warm-up in lifespan).
- **Locations** in stories are dictionaries: `id` (`{cc}-{slug}`), `name`, `admin1`,
  `country_code`, `latitude`, `longitude`, `precision`, `confidence`, optional `timezone`,
  `geoname_id`, `city`, `evidence`, `reference_note`, `source`.

## 5. Storage

SQLAlchemy 2 async models (`Search`, `Location`, `Story`, `Article`, `ProviderRun`). The default
local URL is SQLite (`aiosqlite`); PostgreSQL (`asyncpg`) is used by Docker Compose. On PostgreSQL
`init_db` enables `postgis`, creates GiST expression indexes on story/location geography points,
and a full-text search index on story titles. All timestamps are stored in UTC.

## 6. Frontend architecture

- **Next.js 16 App Router**, React 19, TypeScript strict, Tailwind CSS 4 (base import) plus a
  hand-authored design system in `src/app/globals.css`.
- **State**: Zustand store (`src/store/useAtlas.ts`) holds boot data, preferences, search status,
  live telemetry, active context, story detail and map toggles. `src/store/controller.ts` is the
  module-level orchestrator: boot, SSE consumption, context searches, story detail, timeline
  playback, map fly targets, locale persistence.
- **Map**: `GlobeCanvas` (dynamically imported, client-only) wraps MapLibre GL JS 5 with a custom
  style (`src/lib/mapStyle.ts`): image source Earth texture, `background-pattern` starfield, sky
  and atmosphere halo, country fill/line/glow/labels, graticule, clustered story locations,
  animated pulse layers driven by a throttled rAF loop, selected-location layers and DOM-safe
  popups. The engine is isolated behind this component so it can be replaced.
- **Camera**: global zoom is computed from the free space between overlays using MapLibre's globe
  radius formula (`r = worldSize / 2π / cos(lat)`), country framing uses a manual Mercator fit
  (`countryCamera`) because MapLibre's `fitBounds` mis-centres on globe projection, city/story
  targets use precision-aware zoom levels. Padding follows panel state and RTL mirrored insets.
- **Motion**: Framer Motion for popovers, modals, sheet and overlays; rAF-driven camera rotation
  and pulse animation; CSS keyframes for scan rings and skeletons. `prefers-reduced-motion`
  disables animation and auto-rotation.
- **i18n**: complete EN / FR / AR dictionaries (`src/lib/i18n.ts`); Arabic switches the document to
  `dir="rtl"`, mirrors panels, controls and padding, and uses Arabic map labels (`name_ar`).
- **Resilience**: search cancellation, one reconciliation call to `/api/news/search/{id}` when the
  stream closes early, error/empty/skeleton states everywhere, WebGL fallback message, toast
  notifications, URL `?story=` deep link for sharing.

## 7. Performance & reliability

- Provider requests are concurrent with explicit timeouts and bounded concurrency (RSS semaphore);
  metadata enrichment and Nominatim lookups are rate-limited and cached.
- Provider payloads and finished search results are cached (TTL configurable); repeated identical
  searches replay stored SSE events from the DB.
- Search cancellation stops in-flight network work and publishes a terminal event.
- SSE runs over plain HTTP with replay and heartbeats (no extra infrastructure required).
- Every response carries `X-Request-ID` and `X-Process-Time-Ms`; provider runs are tracked in
  `ProviderStatusTracker` and exposed at `/api/providers/status`.
- Database indexes: search status/created, story search/country/published, article story, location
  ids, plus PostGIS GiST and full-text indexes on PostgreSQL.

## 8. Extension points

- **New provider**: implement `NewsProvider.fetch(ctx) -> ProviderResult`, register it in
  `app/providers/registry.py`. Normalisation, dedup, ranking, caching and UI work unchanged.
- **New geocoder**: implement the same interface as `Geocoder.geocode_remote` / `geocode_name` and
  select via `GEOCODING_PROVIDER`.
- **New AI model**: any OpenAI-compatible endpoint via `LLM_BASE_URL` / `LLM_MODEL` / `LLM_API_KEY`.
- **New language**: extend dictionaries in `app/registry/catalog.py` (country translations already
  cover many languages), classifier keywords, query parser patterns and `frontend/src/lib/i18n.ts`.
- **New country data**: edit `scripts/build_assets.py` inputs and rebuild; no country is hardcoded.
