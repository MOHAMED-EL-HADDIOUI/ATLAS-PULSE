# ATLAS PULSE — Methodology

This document defines how ATLAS PULSE interprets queries, retrieves and clusters reporting,
extracts and validates locations, ranks stories, labels verification status and produces
summaries and statistics. Every number shown in the interface comes from one of these documented
procedures.

## 1. Query understanding (`app/services/query_parser.py`)

Natural-language queries in **English, French and Arabic** are normalised (diacritics removed,
Arabic tatweel/diacritics stripped, punctuation normalised, date words like “today / aujourd'hui /
اليوم” recognised) and resolved deterministically against the country registry, gazetteer cities
and region definitions.

Output fields:

| Field | Meaning |
|-------|---------|
| `country`, `country_name` | ISO alpha-2 target resolved from names, codes, aliases and translations |
| `city`, `city_location` | Gazetteer city (with coordinates, timezone, precision) |
| `region`, `region_name` | Macro-region (`africa`, `middle-east`, `europe`, …) or sub-region (`maghreb`, `sahel`, `gulf`, `levant`, …) |
| `target_type` | `country`, `city`, `region` or `global` |
| `date_range` + `date_start`/`date_end` | Window in UTC, computed from the **local timezone** of the target |
| `timezone`, `local_time` | IANA timezone and current local time of the target |
| `categories` | Zero or more of the 17 classifier categories |
| `sort` | `importance` (default) or `recency` |
| `language`, `output_language` | Requested content language (`auto` default) and detected language of the query |
| `keywords`, `limit`, `is_global`, `is_breaking` | Free-text topic terms, max stories, scope flags |

Date windows: `now` = rolling 24 h; `today` = local calendar day (if the local day is younger than
3 h, a rolling 24 h window is used so the result is never near-empty); `yesterday` = previous local
day; `last_7_days` / `last_30_days` = rolling windows; custom phrases (“last 6 hours”, “last 3
days”, “last 2 months”) are supported. All timestamps are stored and compared in UTC; display uses
the relevant local timezone.

## 2. Retrieval providers

| Provider | Role | Notes |
|----------|------|-------|
| `GdeltProvider` | International discovery via GDELT DOC 2.0 ArtList API | Language-aware query builder (country, region, category, keywords), shared throttle (`GDELT_MIN_INTERVAL_SECONDS`, default 6 s), request timeout (12 s), **no retry by default** and a cooldown (90 s) after HTTP 429. Rate limits are reported as a non-fatal provider error. Adds query-match location hints at reduced confidence. |
| `RssProvider` | Direct publisher RSS/Atom feeds | 160 curated feeds (`app/data/feeds.json`) in 18 languages, scoped globally / by country / by region; concurrent fetch with bounded semaphore and 8 s timeout; `feedparser` parsing in worker threads; date anomaly clamping; caching. |
| `OfficialFeedProvider` | Official / institutional feeds | Same engine restricted to feeds flagged `official` (government, central banks, statistical agencies, international organisations). |
| `CommercialProvider` | Optional NewsAPI-compatible API | Enabled only when `NEWSAPI_KEY` is configured. |
| `DemoProvider` | Demo-mode sample records | Only active when `DEMO_MODE=true`; never mixed with live data. Records are prefixed `[DEMO SAMPLE]` and carry a synthetic `demo.atlaspulse.local` domain. |

Every provider returns `ProviderResult(articles: list[NormalizedArticle], ok, error, latency_ms,
requests, cache_hit, rate_limited, detail)`. A provider failure, timeout or rate limit never fails
the search; the brief and provider telemetry show exactly how many providers responded.

**Normalisation** (`_prepare_articles`): HTML cleaning, language detection (Arabic/French/English
script heuristics correcting mislabelled feeds), category classification (feed `category_focus` +
weighted multilingual keyword regexes over headline and excerpt), source profile resolution
(tier 1 established international/national, tier 2 established regional/digital, tier 3
unrated; official flag; state-affiliated flag), date-window filtering, and scope filtering
(`in_query_scope`: country/city/region targets drop stories located outside the target when the
location is known).

**Metadata enrichment** (live mode only): discovery articles without an excerpt (typically GDELT)
are fetched with a bounded, SSRF-safe OpenGraph/meta-description reader (public HTTP(S) only,
redirect and size limits, 3.2 s timeout, concurrency 8, `METADATA_ENRICH_LIMIT`). Enrichment is
best-effort and never blocks completion.

## 3. Deduplication and same-event clustering (`app/services/dedup.py`)

1. **URL deduplication** — URLs are canonicalised (scheme/host lower-cased, `www.` removed,
   fragment and tracking parameters such as `utm_*`, `fbclid`, `gclid`, `mc_*` stripped, query
   parameters sorted). Duplicates are merged, keeping the most complete record (summary presence,
   publication date, source tier, freshness) and unioning `providers_seen` / `feed_ids_seen`.
2. **Near-duplicate merge** — same publisher domain, publication times within 48 h and title
   similarity ≥ 0.93 are folded into one article.
3. **Story clustering** — conservative single-pass clustering over unique articles ordered by time:
   - Stories with **different resolved cities/districts/venues are never merged** (location
     conflict guard); different countries/regions conflict as well.
   - Same-language pairs require title similarity ≥ 0.68 (0.58 with same location, 0.55 same
     domain) **and** content-token Jaccard ≥ 0.42.
   - Cross-language pairs are only merged on very high similarity (≥ 0.80) within a 36 h window
     with shared numbers or ≥ 2 shared tokens.
   - Template/sports-score collisions are guarded by the content-token overlap requirement.
   - The cluster's primary article is the most complete / most authoritative record; the location is
     chosen as the most precise, then highest-confidence, then primary member's location; the
     earliest known publication is kept as first publication.
4. **Independent sources** (`cluster_sources`) — distinct publisher **domains** with the best
   metadata per domain, ordered by official flag, tier and recency. Multiple articles from the
   same domain count as **one** source.

## 4. Event location extraction (`app/services/location_extractor.py`)

The pipeline is deterministic and evidence-first. It receives the cleaned headline and excerpt
(publisher suffix / domain removed only when it matches the article's own source, so a publisher
name can never become an event location).

1. **Explicit country mentions** — aliases, ISO codes and multilingual names (hard-blocked from
   city aliases).
2. **City mentions** — gazetteer matching with Latin and Arabic alias variants (including Arabic
   definite-article and proclitic forms), population-weighted scoring, headline weighting,
   locative-preposition anchoring for ambiguous alternate aliases, and soft-blocking of common
   words. Disambiguation rules:
   - Nested aliases (e.g. “New York” vs “York”) prefer the complete match.
   - Two plausible cities with a small score gap (< 0.30) and without a city-query anchor are
     treated as **ambiguous → unlocated**.
   - Same-name cities in different countries without further context are treated as ambiguous.
3. **Administrative region mentions** — only when no city resolves; marker is the region's
   administrative reference point.
4. **Explicit country only** — a country-level marker at the **country centroid** (never the
   capital by default), confidence 0.5–0.55, with a reference note.
5. **Provider query-match hint** — GDELT returns articles for an exact city/country query term
   that appears in the full body but not in the retrieved headline/excerpt; the city is accepted at
   reduced confidence (0.55) and 0.42 for country, always with evidence noting
   `provider_query_match`.
6. **Venue upgrade** — an explicitly named venue phrase (e.g. “… Airport”, “Stade …, …”) in the
   headline for a resolved city can be geocoded through the offline gazetteer/remote geocoder
   (max 2 per search), upgrading precision to `venue`/`district` with provenance recorded.
7. **Nothing found → unlocated.** The story appears in the **Unlocated reporting** section and is
   never pinned to a capital, country centroid or publisher city.

Precision levels and confidence: `venue` (≥ 0.8), `district`, `city` (usually 0.62–0.79),
`region` (≈ 0.55–0.65), `country` (≈ 0.5–0.55). Every location carries an `evidence` object and
`location_basis` sentence explaining how it was resolved. Coordinates always come from the
GeoNames gazetteer (offline) or the configured Nominatim geocoder — never from a language model.

### Geocoding (`app/services/geocoder.py`)

- **Primary**: offline GeoNames gazetteer (cities15000 + admin1, cached pickle) — instant, no
  network.
- **Fallback**: OpenStreetMap Nominatim for venue phrases and unresolved explicit places, behind
  an async lock, ≥ 1.1 s between requests, a descriptive `User-Agent`, country-code restriction,
  and a 7-day cache. Failures are logged and ignored.

### Optional LLM extraction

For discovery articles without a deterministic location (bounded by `LLM_EXTRACT_LIMIT`), the LLM
may propose a place mention. `validate_llm_location` requires the proposed name (or its
distinctive tokens) to actually occur in the headline/excerpt; the mention is then geocoded by the
platform and can only improve a location if it is more precise. Model-supplied coordinates are
never used.

## 5. Ranking — importance index v1.0 (`app/services/ranking.py`)

```
importance = 100 × ( 0.32·relevance + 0.22·recency + 0.20·corroboration
                   + 0.12·source    + 0.14·geographic )
```

All components are normalised to 0–1. The full breakdown (components, weights, weighted
contributions, per-component notes) is attached to every story and shown in the **Ranking** tab.

| Component | Weight | Definition |
|-----------|--------|------------|
| `relevance` | 0.32 | `0.55 × keyword coverage + 0.25 × category match + 0.20 × target_fit`. Keyword coverage = mean over query topic terms of (1.0 in headline, 0.55 in excerpt, 0.35 in category/tags), neutral 0.75 when the query has no free-text terms. Category match = 1.0 primary, 0.55 secondary tag, else 0 (1.0 when no category restriction). |
| `recency` | 0.22 | `0.5^(age_hours / half_life)` from the latest of publication/update, relative to the window end. Half-life is 18 h for windows ≤ 48 h, 72 h for ≤ 10 days, 168 h otherwise; floor 0.02. |
| `corroboration` | 0.20 | `min(1, ln(n) / ln(4))` where `n` = number of **distinct independent publisher domains** (1 → 0, 2 → 0.5, 4+ → 1). |
| `source` | 0.12 | Mean editorial-tier prior of the top two independent sources: tier 1 = 1.0 (established international/national, official institutions), tier 2 = 0.8 (established regional/digital), tier 3 = 0.58 (unrated/unknown). Tiers are assigned per publisher domain in `feeds.py` / `source_profile`. |
| `geographic` | 0.14 | `(0.5·precision_factor + 0.3·confidence + 0.2·fit) × (0.35 + 0.65·fit)`, with precision factors venue 1.0, district 0.98, city 0.95, region 0.72, country 0.48, unlocated 0. `fit` is the target-fit score (1.0 inside a target country/city/region, 0.0 outside, 0.80 for global). |

`target_fit`: global = 0.80; country = 1.0 if the event location is inside the target country
else 0; city = 1.0 for the city, or a district/venue whose parent city is the target; region =
1.0 if inside the region's country set; unlocated items receive partial fit only where noted.
`sort=importance` orders by importance then latest update; `sort=recency` orders by latest update
then importance.

**Important:** the importance index is an attention-ordering aid, **not** a probability of truth
or a reliability score. It is never presented as verification.

## 6. Verification status and limitations

`verification_status` is computed from evidence only:

- `corroborated` — two or more **independent publisher domains** cover the clustered event.
- `official_source` — single independent source that is an official/institutional feed.
- `unverified` — single independent publisher domain and no official flag.

An AI summary never changes the verification status. Each story lists `verification_limitations`
(e.g. single independent source; AI summary is not independent verification; location is a country
centroid / approximate region; publisher gave no publication date; demo sample record; state-
affiliated source flag present; recent story may receive updates).

## 7. Summaries and brief

- **Without an LLM configured** (`LLM_BASE_URL`/`LLM_MODEL` empty):
  - `ai_summary.method = "extractive"`: `neutral_summary` is a verbatim publisher excerpt (or two
    short sentences of it); `reported_facts` are verbatim sentences from the primary excerpt.
  - `inferred_context` contains **platform metadata analysis** generated from retrieved data
    (source count, precision, recency), explicitly labelled “not reported facts”.
  - `headline_only` is used when no excerpt was supplied; the original article link is offered.
  - The brief is a metadata summary with real statistics (articles, providers, duplicates,
    clusters, located/unlocated, leading places and topics).
- **With an LLM configured** (`LLM_BASE_URL`, `LLM_MODEL`, optional `LLM_API_KEY`):
  - Only the top `LLM_MAX_STORIES` (default 8) ranked stories are sent to the model with their
    retrieved source excerpts; JSON output is requested and validated.
  - The model returns `neutral_summary`, `reported_facts`, `inferred_context` (kept in a separate
    amber block labelled as AI inference) and an optional `event_date`.
  - Labels for demo data are preserved. Disclaimers are always shown (`AI-generated synthesis …
    an AI summary is not independent verification`).

## 8. Statistics and timeline (`app/services/stats.py`)

All statistics are computed from the returned stories and retrieved articles, never invented:
total/located/unlocated stories, located percentage, precision counts, raw/unique/duplicate
article counts, source list and diversity (distinct publisher domains, top-source share),
category distribution, top locations, language mix, country mix, precision distribution,
verification counts, latest update and earliest timestamp.

The timeline uses adaptive buckets (`30m, 1h, 2h, 4h, 6h, 12h, 1d, 7d`) chosen from the window
length, with each point carrying `start`, `end`, `count`, `located` and the story IDs whose first
publication falls in the bucket. The UI timeline supports bucket selection, cumulative scrubbing
and playback.

Country statistics from `/api/countries/{code}/statistics` are aggregated **only from stored
retrievals** for the requested window and carry a coverage note: zero means no matching stored
story, not that no news exists. When no data exists, empty states are shown instead of placeholder
numbers.

## 9. Demo mode

`DEMO_MODE=true` activates only the `DemoProvider`: 16 sample records labelled `[DEMO SAMPLE]`
across Casablanca, Rabat, Marrakesh, Tangier, Fes, Agadir, Paris, Lyon, Nairobi, Lagos, Doha,
Amman, Geneva and New York City, from “DEMO Sample Newswire (not real reporting)”
(`demo.atlaspulse.local`). They exercise every code path (city/country precision, unlocated,
multi-source clustering) without network access. Demo data is never mixed with live data, every
result carries `is_demo: true`, the API returns `demo_mode: true`, and the UI displays a persistent
DEMO ribbon plus labels on cards and briefs.
