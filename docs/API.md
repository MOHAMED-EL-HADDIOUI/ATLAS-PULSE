# ATLAS PULSE — API Reference

Base URL (local): `http://localhost:8000` · OpenAPI docs: `/docs` · ReDoc: `/redoc`

All responses are JSON. Timestamps are ISO-8601 UTC strings (`Z`). Errors use the standard
FastAPI shape `{"detail": "..."}` (422 for validation errors, 404 for unknown resources, 503 when
the service state is unavailable). Requests are traced with `X-Request-ID` and timed with
`X-Process-Time-Ms` response headers.

## Contents

- [GET /api/health](#get-apihealth)
- [GET /api/countries](#get-apicountries)
- [GET /api/countries/{country_code}](#get-apicountriescountry_code)
- [POST /api/news/search](#post-apinewssearch)
- [GET /api/news/search/{search_id}/stream](#get-apinewssearchsearch_idstream)
- [GET /api/news/search/{search_id}](#get-apinewssearchsearch_id)
- [DELETE /api/news/search/{search_id}](#delete-apinewssearchsearch_id)
- [GET /api/news/global](#get-apinewsglobal)
- [GET /api/countries/{country_code}/news](#get-apicountriescountry_codenews)
- [GET /api/countries/{country_code}/statistics](#get-apicountriescountry_codestatistics)
- [GET /api/news/{story_id}](#get-apinewsstory_id)
- [GET /api/news/{story_id}/sources](#get-apinewsstory_idsources)
- [GET /api/locations/{location_id}/news](#get-apilocationslocation_idnews)
- [GET /api/timeline](#get-apitimeline)
- [GET /api/providers/status](#get-apiprovidersstatus)
- [Data objects](#data-objects)

---

## GET /api/health

`200 OK`

```json
{
  "status": "ok",
  "app": "ATLAS PULSE",
  "version": "1.0.0",
  "environment": "development",
  "time_utc": "2026-12-18T08:00:00Z",
  "started_at": "2026-12-18T07:39:00Z",
  "demo_mode": false,
  "capabilities": {
    "database": { "backend": "sqlite", "connected": true },
    "cache": { "backend": "memory", "connected": true },
    "llm": { "configured": false, "model": null, "synthesis_mode": "extractive" },
    "geocoder": {
      "primary": "gazetteer",
      "remote": "nominatim",
      "gazetteer": { "loaded": true, "cities": 34294, "admin1_regions": 3857, "aliases": 233000 }
    },
    "realtime": "in-process SSE event bus",
    "providers_enabled": ["gdelt", "rss", "official", "demo"]
  }
}
```

---

## GET /api/countries

Query parameters: `region` (macro-region key), `q` (name / capital / ISO code search),
`with_stats` (bool, default `true` — adds stored `story_count` / `latest_story_at`).

Response: `{ "count": 245, "countries": [CountryBrief…], "regions": [RegionInfo…], "generated_at": "…" }`

Each country brief includes `code`, `name`, `official_name`, `translations` (`eng`, `fra`, `ara`, …),
`capital`, `centroid` (`[lng, lat]`), `latlng`, `macro_region`, `timezone`, `flag`, `languages`,
`language_codes`, `news_languages`, `population`, `area`, `borders`, `story_count`,
`latest_story_at`. Regions: `global`, `africa`, `middle-east`, `europe`, `asia`,
`north-america`, `south-america`, `oceania` with `center`, `zoom`, `country_count`, `story_count`.
`404` for an unknown region.

## GET /api/countries/{country_code}

Case-insensitive ISO-3166 alpha-2 code (e.g. `MA`). Returns the country profile plus `major_cities`
from the gazetteer. `404` for unknown codes.

---

## POST /api/news/search

Body:

```json
{ "query": "Give me the top news today in Morocco.", "force_refresh": false }
```

`query` is required (1–500 characters); `force_refresh` bypasses the result cache.
Returns `202 Accepted`:

```json
{
  "search_id": "795366b5-9079-4362-8689-2fad64f1ba71",
  "query": "Give me the top news today in Morocco.",
  "parsed_query": {
    "query": "Give me the top news today in Morocco.",
    "country": "MA", "country_name": "Morocco", "region": null, "region_name": null,
    "city": null, "city_location": null, "target_type": "country",
    "date_range": "today", "date_start": "2026-12-17T23:00:00Z", "date_end": "2026-12-18T08:00:00Z",
    "timezone": "Africa/Casablanca", "local_time": "2026-12-18T09:00:00+01:00",
    "categories": [], "sort": "importance", "language": "auto", "output_language": "en",
    "limit": 20, "keywords": [], "is_global": false, "is_breaking": false
  },
  "stream_url": "/api/news/search/795366b5-9079-4362-8689-2fad64f1ba71/stream",
  "status": "queued"
}
```

Parsed fields: `country` / `region` / `city`, `target_type` (`country | city | region | global`),
`date_range` (`now | today | yesterday | last_7_days | last_30_days | custom`), local-timezone
window `date_start`/`date_end`, `timezone`, `categories`, `sort` (`importance | recency`),
`language` (requested) / `output_language` (detected query language), `limit`, `keywords`,
`is_global`, `is_breaking`.

---

## GET /api/news/search/{search_id}/stream

`text/event-stream`. Each event has an `id`, `event:` name and JSON `data:` payload containing
`search_id` and `emitted_at`. Events published before the client connects are replayed; comment
heartbeats (`: keep-alive`) are sent periodically.

| Event | When | Selected `data` fields |
|-------|------|------------------------|
| `search_started` | pipeline begins | `query`, `parsed_query`, `cached` |
| `provider_started` | each provider starts | `provider`, `label`, `kind` |
| `articles_received` | per provider result | `provider`, `label`, `count`, `ok`, `error`, `latency_ms`, `requests`, `cache_hit`, `rate_limited`, `sample_titles` |
| `articles_received` | aggregate | `aggregate: true`, `total_raw`, `providers: [{provider, count, ok, error}]` |
| `articles_deduplicated` | after dedup + date filter | `raw_returned_by_providers`, `within_time_window`, `date_filtered_out`, `unique_count`, `duplicate_urls`, `near_duplicates` |
| `locations_extracted` | deterministic extraction done | `articles_total`, `located`, `unlocated`, `by_precision`, `city_or_finer`, `region_precision` |
| `geocoding_completed` | remote/LLM validation done | `gazetteer_resolved`, `provider_hint_locations`, `osm_resolved`, `remote_requests`, `remote_cache_hits` |
| `stories_ranked` | clusters ranked | `count`, `located_count`, `unlocated_count`, `sort`, `stories` (located preview), `unlocated_stories` |
| `synthesis_completed` | summaries produced | `method`, `model`, `stories_synthesized`, `stories_total`, `note`, `updates: [{id, ai_summary, event_at, location, importance_score, verification_limitations}]` |
| `search_completed` | terminal | the full **SearchResult** (see below) |
| `search_error` | terminal | `error`, `code` |
| `search_cancelled` | terminal | `reason` |

Example stream:

```
event: search_started
data: {"search_id":"7953…","query":"…","parsed_query":{…},"emitted_at":"…"}

event: provider_started
data: {"search_id":"7953…","provider":"rss","label":"Publisher RSS / Atom feeds","kind":"feeds"}

event: search_completed
data: {"search_id":"7953…","status":"completed","stories":[…],"unlocated_stories":[…], …}
```

The browser client uses `fetch` streaming (not `EventSource`) so it can pass an `AbortSignal` for
cancellation and stop at terminal events. When the stream closes without a terminal event, the
client reconciles via `GET /api/news/search/{id}`.

### SearchResult shape (also returned by `/api/news/global` and `/api/countries/{code}/news`)

```json
{
  "search_id": "…", "query": "…", "parsed_query": {…}, "status": "completed",
  "generated_at": "2026-12-18T08:20:00Z", "duration_ms": 2140,
  "is_demo": false, "cached": false,
  "stories": [Story…], "unlocated_stories": [Story…],
  "statistics": {
    "total_stories": 36, "located_stories": 30, "unlocated_stories": 6,
    "located_percentage": 83.3, "city_precision_stories": 24, "region_precision_stories": 5,
    "country_precision_stories": 1, "raw_articles": 96, "unique_articles": 96,
    "duplicates_removed": 0, "articles_returned_by_providers": 100,
    "source_count": 30, "sources": [{ "name": "…", "domain": "…", "story_count": 4, "tier": 1, "official": false }],
    "source_diversity": { "distinct_domains": 28, "top_source_share": 0.08 },
    "top_categories": [{ "key": "economy", "name": "Economy & Business", "count": 10 }],
    "categories": [ … ],
    "top_locations": [{ "location_id": "ps-gaza", "name": "Gaza", "country_code": "PS", "latitude": 31.5, "longitude": 34.47, "precision": "city", "story_count": 4 }],
    "languages": [{ "language": "en", "count": 70 }],
    "countries": [{ "country_code": "PS", "count": 4 }],
    "precision_distribution": [{ "precision": "city", "label": "City", "count": 24 }],
    "verification": { "corroborated_stories": 10, "official_source_stories": 6, "unverified_stories": 20, "status_counts": {…} },
    "corroborated_stories": 10, "single_source_stories": 20,
    "latest_update": "…", "earliest_timestamp": "…"
  },
  "timeline": {
    "granularity": "6h", "bucket_seconds": 21600, "start": "…", "end": "…",
    "window_start": "…", "window_end": "…", "timezone": "UTC", "total_stories": 36,
    "points": [{ "start": "…", "end": "…", "count": 3, "located": 2, "story_ids": ["st_…"] }]
  },
  "brief": { "text": "…", "method": "metadata_summary", "basis": "retrieval metadata + source excerpts", "ai_used_for_story_summaries": false, "model": null, "generated_at": "…", "is_demo": false },
  "providers": [{ "name": "rss", "label": "Publisher RSS / Atom feeds", "kind": "feeds", "ok": true, "count": 90, "error": null, "latency_ms": 2114, "requests": 42, "cache_hit": false, "rate_limited": false }],
  "synthesis": { "method": "extractive", "model": null, "stories_synthesized": 0, "stories_total": 36, "note": "…", "disclaimer": "…" },
  "limits": { … },
  "methodology": { "ranking": {…}, "location_extraction": {…} },
  "disclaimer": "ATLAS PULSE aggregates publicly available reporting from third-party providers and publisher feeds. …"
}
```

---

## GET /api/news/search/{search_id}

`200 OK` — status and final result (served from memory, or rebuilt from stored SSE events after a
restart): `{ search_id, status: "queued|running|completed|error|cancelled", cached, query,
parsed_query, error, result, created_at, completed_at, duration_ms }`. `404` when unknown.

## DELETE /api/news/search/{search_id}

Cancels an in-flight search. `200 { "search_id": "…", "cancelled": true, "status": "cancelled" }`;
if the search already finished `cancelled` is `false` with the current status; `404` when unknown.

---

## GET /api/news/global

Query: `date_range` (default `last_7_days`), `category` or `categories` (comma separated),
`limit` (5–50, default 30), `sort` (`importance | recency`), `language` (default `en`),
`refresh` (bool, default false). Returns a full **SearchResult** with `parsed_query.target_type = "global"`.

## GET /api/countries/{country_code}/news

Query: `date_range`, `categories`, `limit`, `sort`, `language`, `city`, `refresh`. Runs (or reuses)
a structured country/city search and returns a **SearchResult** scoped to the country (or city).

## GET /api/countries/{country_code}/statistics

Query: `date_range` (default `last_7_days`), `categories`. Aggregates **stored** stories for the
country:

```json
{
  "country": { "code": "MA", "name": "Morocco", "flag": "🇲🇦", … },
  "date_range": "last_7_days",
  "window": { "start": "…", "end": "…", "timezone": "Africa/Casablanca" },
  "has_data": true,
  "statistics": { … },
  "total_articles": 12, "distinct_stories": 12,
  "timeline": { "granularity": "6h", "points": [ … ] },
  "latest_stories": [Story…],
  "major_cities": [{ "id": "ma-casablanca", "name": "Casablanca", "latitude": 33.57, "longitude": -7.59, … }],
  "coverage_note": "Counts are computed only from stored ATLAS PULSE retrievals … not a census of all reporting, and zero means no matching story is stored — not that no news exists.",
  "is_demo": false, "generated_at": "…"
}
```

---

## GET /api/news/{story_id}

```json
{
  "story": Story,
  "related_stories": [Story…],
  "map_preview": { "latitude": 33.588, "longitude": -7.611, "precision": "city", "precision_label": "City", "confidence": 0.72, "name": "Casablanca", "country_code": "MA", "reference_note": null },
  "source_count": 1, "corroboration_count": 0,
  "methodology": { "ranking": { "version": "1.0", "weights": {…}, "formula": "…" }, "location_extraction": {…}, "verification": "…" }
}
```

Returns `404` for unknown IDs (including stories that were never stored).

## GET /api/news/{story_id}/sources

```json
{
  "story_id": "st_…", "title": "…",
  "independent_source_count": 2,
  "independent_sources": [{ "name": "…", "domain": "…", "title": "…", "url": "…", "published_at": "…", "language": "en", "provider": "rss", "tier": 1, "official": false, "state_affiliated": false, "tier_label": "…" }],
  "articles": [{ "id": "…", "title": "…", "source_name": "…", "source_domain": "…", "source_url": "https://…", "published_at": "…", "published_at_missing": false, "updated_at": null, "retrieved_at": "…", "language": "en", "provider": "rss", "summary": "…", "is_primary": true }],
  "attribution_note": "…",
  "verification_status": "corroborated", "verification_limitations": ["…"], "total_articles": 2
}
```

## GET /api/locations/{location_id}/news

Query: `date_range` (default `last_30_days`), `categories`, `limit` (default 20). Returns stored
stories whose resolved location matches the location id (`{cc}-{slug}`, URL-encoded):

`{ location, date_range, window: {start, end, timezone}, count, stories: [Story…], statistics, timeline, is_demo }`.
`404` when the location has no stored stories.

## GET /api/timeline

Either `search_id=<id>` (returns the stored search timeline:
`{ timeline, search_id, filters }`) or filters `country`, `region`, `date_range` (default
`last_7_days`), optional `categories`, `limit` — aggregates stored stories into adaptive buckets
(30m, 1h, 2h, 4h, 6h, 12h, 1d, … depending on the window length).

## GET /api/providers/status

`{ providers: [{ name, label, kind, enabled, description, healthy, requires_key, configured, stats: { runs, successes, failures, articles_total, requests_total, last_run_at, last_success_at, last_error, last_latency_ms, last_articles, consecutive_failures, rate_limited } }], llm: { enabled, provider, model, base_url, mode, note }, geocoder: { primary, remote, enabled, stats, gazetteer }, cache: { backend, hits, misses }, demo_mode, orchestrator: { active_searches, recent_channels }, generated_at }`

---

## Data objects

### Story

```json
{
  "id": "st_c006f212e812149da641d3",
  "title": "…", "original_title": "…",
  "language": "en", "category": "politics", "category_name": "Politics", "tags": ["…"],
  "summary": "…",
  "ai_summary": {
    "neutral_summary": "…",
    "reported_facts": ["…"],
    "inferred_context": ["Platform-analysis note generated from retrieval metadata…"],
    "method": "extractive",
    "model": null,
    "generated_at": "…",
    "labels": { "reported_facts": "…", "inferred_context": "Platform metadata analysis — not reported facts" },
    "disclaimer": "…"
  },
  "summary_method": "extractive",
  "source_name": "…", "source_url": "https://…", "source_domain": "…", "image_url": null,
  "published_at": "…", "updated_at": null, "latest_published_at": "…", "event_at": null, "retrieved_at": "…",
  "country_code": "MA", "country_name": "Morocco",
  "location": {
    "id": "ma-casablanca", "name": "Casablanca", "admin1": "Casablanca-Settat", "country_code": "MA",
    "latitude": 33.588, "longitude": -7.611, "precision": "city", "confidence": 0.72,
    "timezone": "Africa/Casablanca", "geoname_id": 2553604, "population": 3144909,
    "source": "gazetteer:geonames",
    "evidence": { "matched_text": "Casablanca", "field": "title", "rule": "gazetteer_city_mention", "mention_count": 2 },
    "reference_note": null
  },
  "location_basis": "City resolved to Casablanca, MA (GeoNames 2553604) from a mention in the headline; …",
  "precision_label": "City",
  "importance_score": 77.8,
  "importance_breakdown": {
    "methodology_version": "1.0", "importance_score": 77.8,
    "components": { "relevance": 0.9, "recency": 0.82, "corroboration": 0.5, "source": 0.9, "geographic": 1.0 },
    "weights": { "relevance": 0.32, "recency": 0.22, "corroboration": 0.2, "source": 0.12, "geographic": 0.14 },
    "weighted": { "relevance": 0.288, … }, "notes": { … }
  },
  "corroboration_count": 0, "source_count": 1,
  "independent_sources": [{ "name": "…", "domain": "…", "tier": 1, "official": false, "url": "…" }],
  "verification_status": "unverified",
  "verification_limitations": ["Only one independent publisher domain was retrieved for this story.", "…"],
  "providers": ["rss"], "is_demo": false, "published_at_missing": false
}
```

`location` is `null` for stories in `unlocated_stories`. `verification_status` is one of
`corroborated`, `official_source`, `unverified`.

### SSE payloads

Event envelopes: `{ "id": <n>, "event": "<name>", "data": { …, "search_id": "…", "emitted_at": "…" } }`.
`emitted_at` is added by the event bus; `search_completed` data is the complete SearchResult plus
the envelope fields.
