# ATLAS PULSE — Data Sources, Attribution & Licensing

ATLAS PULSE aggregates publicly available reporting and links every story to its original
publisher. This document lists every external data source, asset and library used, its role, its
terms and the attribution shown in the product (map attribution line + this file).

## Live news providers

| Source | Role | Terms / notes |
|--------|------|---------------|
| **GDELT DOC 2.0 API** (`api.gdeltproject.org/api/v2/doc/doc`, mode `ArtList`) | International discovery of articles matching a query (multilingual). | Public API maintained by The GDELT Project. The public endpoint throttles to roughly one request every 5 seconds and may return HTTP 429; ATLAS PULSE throttles, does not retry by default and applies a 90-second cooldown after a rate limit. GDELT supplies metadata (title, URL, source domain, seen date, language); the article itself is always attributed to and linked at its original publisher. |
| **Publisher RSS / Atom feeds** (`backend/app/data/feeds.json`) | Direct ingestion of publisher-provided feeds — the primary corpus for live coverage. | 160 curated feeds from reputable international, national, regional and local publishers across 18 languages (English, French, Arabic, German, Spanish, Italian, Dutch, Swedish, Norwegian, Danish, Slovak, Hungarian, Romanian, Greek, Japanese, Vietnamese, Portuguese). Feeds are public syndication endpoints; content remains © the respective publishers. Feed URLs, names, languages, scope, tier and official flags are recorded in `feeds.json`. `scripts/build_feeds.py` validates feeds before inclusion. |
| **Official / institutional feeds** (subset of `feeds.json` with `official: true`) | Primary-source government, central-bank, statistical and international-organisation feeds. | Public official feeds; flagged as `official` and counted as `official_source` when single-sourced. |
| **NewsAPI-compatible commercial APIs** (optional, `NEWSAPI_KEY`) | Optional commercial discovery. | Disabled unless a key is configured. The operator is responsible for the provider's terms and quota. |

Publisher attributions: every story card, detail panel and evidence list shows the source name and
links to the original URL (`source_url` / `/api/news/{story_id}/sources`). ATLAS PULSE does not
republish full article text; it shows short excerpts supplied by the feeds and generated summaries
with clear attribution.

**Rate limiting and respectful use.** RSS fetching is concurrent but bounded (`RSS_MAX_CONCURRENCY`,
default 40) with 8-second per-feed timeouts. Nominatim requests are serialised with ≥ 1.1 s spacing,
a descriptive `User-Agent` and a 7-day cache, per the OpenStreetMap Foundation usage policy.

## Geographic reference data

| Dataset | Role | License / attribution |
|---------|------|-----------------------|
| **Natural Earth** 1:50m Admin 0 – Countries | Country boundary polygons (`frontend/public/geo/world-countries.geo.json`) and label points; merged per ISO code, coordinates rounded to 3 decimals, plus an approximate area used for label placement priority. | Public domain — *Made with Natural Earth* (naturalearthdata.com). |
| ** GeoNames** Cities15000 and admin1CodesASCII (`cities15000.zip`, `admin1CodesASCII.txt`) | Offline gazetteer (`backend/app/data/gazetteer_cache.pkl.gz`, built by `scripts/build_gazetteer_cache.py`): ~34 000 cities, ~3 850 admin-1 regions, population, coordinates, timezone. | © GeoNames, licensed under **Creative Commons Attribution 4.0 (CC BY 4.0)** — geonames.org. |
| **mledoze/countries** | Country registry (`backend/app/data/countries.json`): names and translations (including Arabic and French), ISO codes, capitals, centroid/latlng, languages, borders, population, area, flag emoji. | **ODbL** (Open Database License) — github.com/mledoze/countries. |
| **OpenStreetMap / Nominatim** | Optional remote geocoding fallback for venue phrases and unresolved explicit places (cached, rate-limited). | Geocoding © OpenStreetMap contributors, **ODbL**; Nominatim usage policy. |
| **IANA tz database** via `timezonefinder` | Local timezones for coordinates. | MIT (timezonefinder), public-domain tz data. |

## Imagery & map assets

| Asset | Origin | License / attribution |
|-------|--------|-----------------------|
| `frontend/public/geo/earth-observation.webp` / `.jpg` | Composite day/navy-satellite texture with Black Marble city lights built by `scripts/build_earth_textures.py` from NASA Blue Marble / Black Marble derivative textures (`earth-blue-marble.jpg`, `earth-night.jpg`, `earth-topology.png`) distributed with the open-source `three-globe` example assets (cdn.jsdelivr.net/npm/three-globe). | NASA imagery is public domain; three-globe is MIT. ATLAS PULSE applies its own dark “Earth observation” colour grading. |
| `frontend/public/geo/stars-tile.png` | Procedurally generated seamless starfield tile (`scripts/build_earth_textures.py`). | Generated in-project. |
| `frontend/public/geo/graticule.geo.json` | Procedurally generated meridians/parallels. | Generated in-project. |
| `frontend/public/flags/*.svg` | 245 country flag SVGs for crisp cross-platform display. | **flag-icons** by lipis (github.com/lipis/flag-icons), **MIT** license. |
| `frontend/public/fonts/NotoSansRegular/*.pbf` | Map glyphs (Latin, Latin-extended, Arabic ranges) for MapLibre symbol layers. | **Noto Sans** — SIL Open Font License 1.1; glyph PBFs from ProtoMaps basemaps-assets. |

## Fonts (self-hosted via Fontsource)

| Font | Usage | License |
|------|-------|---------|
| **Inter Variable** | Interface typography | SIL Open Font License 1.1 |
| **Newsreader Variable** | Editorial headlines / brief title | SIL Open Font License 1.1 |
| **JetBrains Mono Variable** | Coordinates, timestamps, technical metadata | SIL Open Font License 1.1 |
| **Cairo Variable** | Arabic UI and Arabic editorial text | SIL Open Font License 1.1 |

## Software

- **Backend**: FastAPI, Uvicorn, Pydantic, pydantic-settings, SQLAlchemy, asyncpg, aiosqlite,
  httpx, feedparser, redis-py, timezonefinder, python-dateutil.
- **Frontend**: Next.js, React, TypeScript, Tailwind CSS (base import), MapLibre GL JS
  (BSD-3-Clause), Framer Motion, GSAP, Zustand, lucide-react (ISC), Fontsource packages.
- **Infrastructure**: PostgreSQL + PostGIS, Redis, Docker images (`postgis/postgis`, `redis:alpine`,
  `python:3.12-slim`, `node:22-alpine`).

## Demo data

`backend/app/data/demo_articles.json` contains 16 fictional sample records created for interface
demonstration and automated tests. They are labelled `[DEMO SAMPLE]`, use the synthetic source
“DEMO Sample Newswire (not real reporting)” and the reserved domain `demo.atlaspulse.local`. Demo
mode is always visibly marked in the UI (`DEMO` ribbon, tags on cards, brief note) and in the API
(`is_demo: true`, `demo_mode: true`). Demo records are never presented as, or mixed with, current
reporting.

## Responsible use & takedowns

ATLAS PULSE surfaces headlines, short publisher-supplied excerpts and links. If you operate a
public deployment, respect each publisher's terms and robots directives for feeds you add, keep the
Nominatim usage policy, and provide a contact address in `NOMINATIM_USER_AGENT`. Publishers who
wish to be removed from `feeds.json` can be removed without code changes (re-run
`scripts/build_feeds.py` or edit the JSON).
