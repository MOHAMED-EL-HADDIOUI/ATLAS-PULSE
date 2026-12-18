<p align="center">
  <img src="docs/assets/banner.svg" alt="ATLAS PULSE — Global Geospatial News Intelligence" width="100%">
</p>

<p align="center">
  <img src="docs/assets/logo.svg" alt="ATLAS PULSE logo" width="46">
</p>

<h3 align="center">The world is the interface — and every news story has a place on Earth.</h3>

<p align="center">
  <em>Ask the world in plain language. Watch real reporting land on a living 3D Earth —<br>
  with evidence-based locations, transparent ranking and attribution you can inspect.</em>
</p>

<p align="center">
  <img alt="Python" src="https://img.shields.io/badge/Python-3.12-3776AB?style=for-the-badge&logo=python&logoColor=white">
  <img alt="FastAPI" src="https://img.shields.io/badge/FastAPI-0.168-009688?style=for-the-badge&logo=fastapi&logoColor=white">
  <img alt="Next.js" src="https://img.shields.io/badge/Next.js-16-000000?style=for-the-badge&logo=nextdotjs&logoColor=white">
  <img alt="React" src="https://img.shields.io/badge/React-19-0B1220?style=for-the-badge&logo=react&logoColor=61DAFB">
  <img alt="TypeScript" src="https://img.shields.io/badge/TypeScript-5.9-3178C6?style=for-the-badge&logo=typescript&logoColor=white">
</p>
<p align="center">
  <img alt="MapLibre GL JS" src="https://img.shields.io/badge/MapLibre_GL_JS-5-396CB2?style=for-the-badge">
  <img alt="PostgreSQL + PostGIS" src="https://img.shields.io/badge/PostgreSQL_+_PostGIS-16-4169E1?style=for-the-badge&logo=postgresql&logoColor=white">
  <img alt="Redis" src="https://img.shields.io/badge/Redis-7-DC382D?style=for-the-badge&logo=redis&logoColor=white">
  <img alt="Backend tests" src="https://img.shields.io/badge/backend_tests-42_passing-5ED6A0?style=for-the-badge&logo=pytest&logoColor=white">
  <img alt="E2E tests" src="https://img.shields.io/badge/E2E_tests-9_passing-2EAD33?style=for-the-badge&logo=playwright&logoColor=white">
</p>

<p align="center">
  <a href="#-quick-start"><kbd>Quick start</kbd></a> &nbsp;·&nbsp;
  <a href="docs/API.md"><kbd>API reference</kbd></a> &nbsp;·&nbsp;
  <a href="docs/METHODOLOGY.md"><kbd>Methodology</kbd></a> &nbsp;·&nbsp;
  <a href="docs/ARCHITECTURE.md"><kbd>Architecture</kbd></a> &nbsp;·&nbsp;
  <a href="docs/DATA_SOURCES.md"><kbd>Data sources</kbd></a>
</p>

---

## 🌍 What is ATLAS PULSE?

**ATLAS PULSE** is a full-stack, real-time global news intelligence platform where **geography is the centrepiece**. Type a question the way you'd ask a person — *"Give me the top news today in Morocco."* — and the platform:

1. **Understands** the country, city, region, topic, and date window in the target's local timezone.
2. **Retrieves** reporting concurrently from GDELT, 160 curated publisher RSS/Atom feeds, official/institutional feeds and optional commercial APIs.
3. **Deduplicates & clusters** articles conservatively into same-event stories with independent source counts.
4. **Locates** each event from evidence — never from a publisher's HQ, never a hallucinated coordinate.
5. **Geocodes** against a bundled GeoNames gazetteer with a cached OpenStreetMap Nominatim fallback.
6. **Ranks** with a documented 0–100 importance index and evidence-only verification labels.
7. **Streams** every stage live over Server-Sent Events straight into a cinematic 3D Earth and dashboard.

It is built to be **real**: every story links to its original publisher, every number is computed from retrieved data, and **demo mode** is always visibly marked `DEMO`.

> **Screenshots below were captured in DEMO mode** — sample records clearly labelled `[DEMO SAMPLE]` to exercise every part of the interface without network access.

---

## 📸 A look inside

<p align="center">
  <img src="docs/screenshots/03-morocco.jpg" alt="Morocco country view — highlighted borders, mapped stories, country dashboard and timeline" width="100%">
  <br>
  <sub><b>Country exploration</b> — “Give me the top news today in Morocco.” The Earth flies in, borders glow, and a contextual dashboard appears.</sub>
</p>

<table>
  <tr>
    <td width="50%">
      <img src="docs/screenshots/01-globe.jpg" alt="Global 3D Earth with clustered and individual story markers">
      <br><sub><b>Global Earth</b> — night-lit Earth, country labels, clustered markers &amp; pulsing story points.</sub>
    </td>
    <td width="50%">
      <img src="docs/screenshots/02-scanning.jpg" alt="Live SSE pipeline telemetry during a search">
      <br><sub><b>Live pipeline</b> — intent chips, stage-by-stage SSE telemetry and a scanning overlay while providers respond.</sub>
    </td>
  </tr>
  <tr>
    <td width="50%">
      <img src="docs/screenshots/04-story.jpg" alt="Story detail panel with summary, facts, metadata and mini-map">
      <br><sub><b>Story intelligence</b> — synthesis, reported facts, platform analysis, mini-map with precision &amp; confidence.</sub>
    </td>
    <td width="50%">
      <img src="docs/screenshots/05-ranking.jpg" alt="Transparent ranking breakdown">
      <br><sub><b>Transparent ranking</b> — every importance score is broken down into five weighted, inspectable components.</sub>
    </td>
  </tr>
  <tr>
    <td width="50%">
      <img src="docs/screenshots/06-evidence.jpg" alt="Source evidence tab with original publisher articles">
      <br><sub><b>Source evidence</b> — original articles, independent publisher domains, tiers, official flags and limitations.</sub>
    </td>
    <td width="50%">
      <img src="docs/screenshots/07-casablanca.jpg" alt="Casablanca location filter zoomed to the city">
      <br><sub><b>Local intelligence</b> — pick Casablanca: the camera zooms to the city and the feed filters to mapped reporting there.</sub>
    </td>
  </tr>
</table>

<table>
  <tr>
    <td width="50%" valign="top">
      <img src="docs/screenshots/09-arabic.jpg" alt="Arabic RTL interface with Arabic map labels">
      <br><sub><b>العربية · RTL</b> — full Arabic interface, mirrored layout and Arabic country labels on the globe.</sub>
    </td>
    <td width="50%" valign="top">
      <img src="docs/screenshots/08-providers.jpg" alt="Providers and live status dialog">
      <br><sub><b>Providers &amp; live status</b> — health, latency, rate limits, cache, geocoder and AI synthesis configuration.</sub>
    </td>
  </tr>
</table>

<p align="center">
  <img src="docs/screenshots/10-mobile-home.jpg" alt="ATLAS PULSE on mobile with bottom-sheet feed" width="255">
  &nbsp;&nbsp;&nbsp;
  <img src="docs/screenshots/11-mobile-story.jpg" alt="ATLAS PULSE mobile story detail in expanded sheet" width="255">
  <br>
  <sub><b>Mobile</b> — full-screen Earth, top search, draggable bottom-sheet feed and expandable story detail.</sub>
</p>

---

## ✨ Why it feels different

| | |
|:--|:--|
| 🛰️ **Cinematic Earth observation** | MapLibre GL JS globe with a NASA Blue Marble / Black Marble derived satellite texture, atmosphere halo, seamless starfield, graticule, hover/selected country glow and smooth precision-aware camera fly-tos. |
| 🧠 **Multilingual natural language** | Deterministic EN · FR · AR intent parsing into `{country, city, region, date_range, categories, sort, language, limit}` with local-timezone windows (`Africa/Casablanca`, `Asia/Tokyo`, …). |
| 📡 **Live SSE pipeline** | `search_started → provider_started → articles_received → articles_deduplicated → locations_extracted → geocoding_completed → stories_ranked → synthesis_completed → search_completed`. No artificial delays — results appear the instant they're ranked. |
| 📍 **Evidence-first locations** | Precision levels `venue → district → city → region → country`, confidence bars and a plain-language *"Why this location?"* basis. Ambiguous headlines stay **unlocated**. Country-only evidence uses the **centroid — never the capital by default**. |
| 🧾 **Verification without theatre** | `corroborated` only when ≥ 2 independent publisher domains cover the event; `official_source` only for official feeds; an AI summary never counts as verification. |
| ⚖️ **Transparent ranking** | `importance = 100 × (0.32 relevance + 0.22 recency + 0.20 corroboration + 0.12 source + 0.14 geographic)` — each component visible per story. |
| 🤖 **Optional AI, graceful fallback** | Any OpenAI-compatible endpoint. With no model: verbatim publisher excerpts + metadata brief. With a model: top-ranked stories only, structured JSON, and model-suggested places re-validated against the text and geocoded by the platform. |
| 🧩 **Provider-independent** | GDELT 429s are surfaced transparently and the pipeline continues on publisher feeds. One provider failing never fails a search. |
| 🌐 **Global by design** | 245 countries, 160 curated feeds in 18 languages, macro & sub-regions, 17 categories, RTL support. Morocco is a first-class citizen, not a hard-coded special case. |
| ♿ **Crafted UX** | Framer Motion transitions, keyboard shortcuts (`/`, `⌘K`, `Esc`, arrow-key timeline scrubbing), `prefers-reduced-motion`, WebGL fallback, mobile bottom sheet, shareable `?story=` links. |

---

## ⚙️ How it works

```mermaid
flowchart LR
  Q["💬 Ask the world<br/>EN · FR · AR"] --> P["Intent parser<br/>place · topic · local time"]
  P --> R["Providers<br/>GDELT · RSS · Official"]
  R --> D["Deduplicate<br/>URLs · near-copies"]
  D --> L["Extract locations<br/>gazetteer evidence"]
  L --> G["Geocode<br/>GeoNames · OSM"]
  G --> C["Cluster & rank<br/>independent sources"]
  C --> S["Synthesize<br/>LLM or extractive"]
  S --> ST["Statistics<br/>timeline · brief"]
  ST --> E["🌍 3D Earth<br/>dashboard · story detail"]
  R -. "SSE pipeline events" .-> E
```

<details>
<summary><b>Full system architecture</b></summary>
<br>

```
┌──────────────────────────── Next.js 16 (React 19, TypeScript) ────────────────────────────┐
│  TopBar · SearchBar + pipeline telemetry · LeftPanel (theatres, topics, time, layers,     │
│  countries) · GlobeCanvas (MapLibre GL JS globe) · RightPanel (brief, dashboard, feed,    │
│  story detail: Report / Evidence / Ranking) · TimelineBar · MobileSheet · Modals          │
└───────────────────────────────┬───────────────────────────────────────────────────────────┘
                                │ REST + SSE (fetch streaming)
┌───────────────────────────────▼──────────────────────── FastAPI (Python 3.12) ────────────┐
│  app/api/routes.py            health · countries · global · search (+SSE, cancel) ·       │
│                               story detail/sources · location news · timeline · providers│
│  SearchOrchestrator           query → providers → normalize → dedup → cluster →           │
│                               location extraction → geocode → rank → synthesize → brief  │
│  Providers                    GdeltProvider · RssProvider · OfficialFeedProvider ·       │
│                               optional CommercialProvider (NewsAPI-compatible) · Demo    │
│  Services                     query_parser · classifier · dedup · location_extractor ·    │
│                               geocoder · ranking · llm · summarizer · metadata · stats    │
│  Registry                     countries (245) · feeds (160) · gazetteer (GeoNames)        │
│  Storage                      SQLAlchemy async: SQLite (dev) or PostgreSQL + PostGIS      │
│  Cache / Realtime             Redis or in-process cache · in-process SSE event bus       │
└───────────────────────────────────────────────────────────────────────────────────────────┘
```

More detail: [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) · [`docs/METHODOLOGY.md`](docs/METHODOLOGY.md)

</details>

---

## 💬 Try asking

| Query | What happens |
|-------|--------------|
| `Give me the top news today in Morocco.` | Fly-to Morocco · highlighted borders · local-day window (`Africa/Casablanca`) · country dashboard |
| `What's happening in Casablanca right now?` | City-level target · rolling 24 h breaking window · city zoom · Casablanca-only markers |
| `Show me the latest political news in France.` | Country + `politics` classifier filter · recency-weighted ranking · Europe fly-to |
| `Find major events happening in Africa.` | Macro-region target · continental framing · African publishers prioritized |
| `What happened today in the Middle East?` | Region target · Middle East country set · local-day window |
| `أهم الأخبار اليوم في المغرب` | Arabic intent, Arabic RTL interface and Arabic map labels |
| `Actualités politiques en France aujourd'hui` | French intent · French interface output |

Every parsed request is echoed as **intent chips** in the search popover so you can see exactly how your sentence was interpreted.

---

## 🚀 Quick start

### Option A · Local development (SQLite, zero services)

**Prerequisites:** Python **3.11+** (tested on 3.12) · Node.js **20+** (tested on 26)

```bash
# 1 · Backend
cd backend
python -m venv .venv
# Windows: .venv\Scripts\activate    macOS/Linux: source .venv/bin/activate
pip install -r requirements-dev.txt

# DEMO mode — no network needed, sample records clearly marked DEMO
DEMO_MODE=true uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
# LIVE mode — GDELT + publisher RSS/Atom + official feeds
uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```

```bash
# 2 · Frontend (new terminal)
cd frontend
npm install
# frontend/.env.local →  NEXT_PUBLIC_API_URL=http://localhost:8000
npm run dev          # http://localhost:3000
```

Open **http://localhost:3000** — the platform boots, runs a global overview search and streams stories onto the Earth. API docs live at **http://localhost:8000/docs**.

### Option B · Docker Compose (PostGIS + Redis + API + Web)

```bash
cp .env.example .env               # optional: LLM_*, NEWSAPI_KEY, DEMO_MODE=true …
docker compose up --build          # frontend :3000 · backend :8000 · PostGIS :5432 · Redis :6379
```

> PostGIS extension, GiST geographic indexes and full-text indexes are created automatically on first start.

### Option C · Production frontend build

```bash
cd frontend && npm run build && npm run start
```

---

## 🔌 API at a glance

| Method | Endpoint | Purpose |
|:------:|----------|---------|
| `GET` | `/api/health` | Status, capabilities, providers, LLM/geocoder/datastore summary |
| `GET` | `/api/countries` | 245-country registry + regions with coverage counts |
| `GET` | `/api/news/global` | Global overview (same shape as a search result) |
| `POST` | `/api/news/search` | Start a natural-language search → `202 {search_id, parsed_query, stream_url}` |
| `GET` | `/api/news/search/{search_id}/stream` | **SSE** stream of pipeline events + final result |
| `DELETE` | `/api/news/search/{search_id}` | Cancel an in-flight search |
| `GET` | `/api/countries/{code}/news` | Country/city-scoped news search |
| `GET` | `/api/countries/{code}/statistics` | Stored dashboard statistics, timeline, major cities |
| `GET` | `/api/news/{story_id}` | Story detail, ranking methodology, map preview, related coverage |
| `GET` | `/api/news/{story_id}/sources` | Source evidence: retrieved articles + independent publishers |
| `GET` | `/api/locations/{location_id}/news` | Stored stories for a geocoded location |
| `GET` | `/api/timeline` | Adaptive-bucket reporting timeline |
| `GET` | `/api/providers/status` | Provider health, latency, rate limits, cache stats |

**SSE event types**

`search_started` · `provider_started` · `articles_received` · `articles_deduplicated` · `locations_extracted` · `geocoding_completed` · `stories_ranked` · `synthesis_completed` · `search_completed` · `search_error` · `search_cancelled`

```bash
curl -X POST http://localhost:8000/api/news/search \
  -H "Content-Type: application/json" \
  -d '{"query":"Give me the top news today in Morocco."}'
# → { "search_id": "…", "parsed_query": { "country": "MA", "date_range": "today", … }, "stream_url": "/api/news/search/…/stream" }

curl -N http://localhost:8000/api/news/search/<search_id>/stream
```

Full request/response reference: **[`docs/API.md`](docs/API.md)**.

---

## ⚖️ Ranking & responsible reporting

```
importance = 100 × ( 0.32·relevance + 0.22·recency + 0.20·corroboration + 0.12·source + 0.14·geographic )
```

| Component | Weight | What it measures |
|:----------|:------:|:-----------------|
| **Relevance** | 32 % | Query topic terms, category match and fit to the target geography |
| **Recency** | 22 % | Exponential decay from latest publication/update (window-aware half-life: 18 h / 72 h / 168 h) |
| **Corroboration** | 20 % | Independent publisher **domains** covering the event (`log(n)/log(4)`) — same-domain copies never count twice |
| **Source tier** | 12 % | Documented editorial-tier prior: tier 1 = 1.0, tier 2 = 0.8, tier 3 = 0.58 |
| **Geographic** | 14 % | Location precision × confidence × query fit |

- **Ranking is an attention aid — not a probability of truth.**
- **Verification** is computed from evidence only: `corroborated` (≥ 2 independent domains), `official_source`, or `unverified`. Each story lists its limitations.
- **No fabricated data**: no invented articles, coordinates, event dates or statistics. Demo records are always marked `DEMO`.
- **AI summaries separate reported facts from inference**, carry disclaimers, and never change verification status.

Deep dive: **[`docs/METHODOLOGY.md`](docs/METHODOLOGY.md)**.

---

## 🧪 Testing

<table>
<tr>
<td width="50%" valign="top">

**Backend — 42 tests, no external network**

```bash
cd backend
.venv/Scripts/python -m pytest   # Windows
# .venv/bin/python -m pytest     # macOS / Linux
```

Parser (EN/FR/AR, timezones) · location rules · dedup & clustering · ranking & verification · GDELT 429/timeout · RSS parsing/failure · orchestrator pipeline (SSE order, cache replay, degradation, cancellation) · API integration for every endpoint.

</td>
<td width="50%" valign="top">

**Frontend — 9 Playwright E2E tests**

```bash
# with demo backend (:8000) and frontend (:3000) running
cd frontend
npx playwright install chromium
npm run e2e
```

Boot & globe · Morocco search, fly-to, detail tabs, city filter · France politics · Arabic RTL + Arabic map labels · providers & methodology dialogs · focus mode · mobile bottom sheet & drawer.

</td>
</tr>
</table>

---

## 🗂️ Project structure

```text
ATLAS PULSE/
├─ backend/
│  ├─ app/
│  │  ├─ api/routes.py            REST + SSE endpoints
│  │  ├─ providers/               NewsProvider ABC + GDELT · RSS · Official · Commercial · Demo
│  │  ├─ registry/                country catalog · feed registry · gazetteer
│  │  ├─ services/                parser · dedup · location extractor · geocoder · ranking
│  │  │                           LLM client · summarizer · metadata · stats · orchestrator
│  │  ├─ data/                    countries.json · feeds.json · gazetteer cache · demo records
│  │  └─ main.py                  lifespan · CORS · request-ID & timing middleware
│  ├─ tests/                      pytest unit + integration suites (42 tests)
│  └─ Dockerfile · requirements*.txt · pyproject.toml
├─ frontend/
│  ├─ src/app/                    Next.js App Router + design system (globals.css)
│  ├─ src/components/             GlobeCanvas · SearchBar · panels · StoryDetail · TimelineBar …
│  ├─ src/store/                  Zustand store + orchestration controller
│  ├─ src/lib/                    types · API/SSE client · i18n EN/FR/AR · map style · formatting
│  ├─ public/geo, flags, fonts    earth texture · starfield · boundaries · flags · glyphs
│  ├─ e2e/                        Playwright desktop + mobile specs
│  └─ Dockerfile · playwright.config.ts
├─ docs/
│  ├─ screenshots/                product captures used in this README
│  ├─ assets/                     logo + banner
│  ├─ API.md · ARCHITECTURE.md · METHODOLOGY.md · DATA_SOURCES.md
├─ scripts/                       reproducible asset builders (countries, feeds, gazetteer, textures)
├─ docker-compose.yml             PostGIS + Redis + backend + frontend
└─ .env.example
```

---

## 📚 Documentation & attribution

| Document | Contents |
|----------|----------|
| [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) | System design, request lifecycle, modules, geographic data model, frontend architecture, reliability |
| [`docs/API.md`](docs/API.md) | Every endpoint, SSE event payloads, data objects and examples |
| [`docs/METHODOLOGY.md`](docs/METHODOLOGY.md) | Query understanding, retrieval, dedup/clustering, location extraction, ranking, verification, summaries, demo mode |
| [`docs/DATA_SOURCES.md`](docs/DATA_SOURCES.md) | Full attribution & licensing for every dataset, asset, font and library |

**Attribution in brief:** Natural Earth (public domain) · GeoNames (CC BY 4.0) · mledoze/countries (ODbL) · OpenStreetMap / Nominatim (ODbL, rate-limited & cached) · GDELT DOC 2.0 · publisher RSS/Atom feeds (© respective publishers, always linked) · NASA Blue Marble / Black Marble textures via three-globe (public domain / MIT) · flag-icons (MIT) · Noto Sans glyphs & Inter / Newsreader / JetBrains Mono / Cairo fonts (SIL OFL) · MapLibre GL JS (BSD-3-Clause).

---

<p align="center">
  <img src="docs/assets/logo.svg" alt="" width="40">
  <br><br>
  <b>ATLAS PULSE</b> — <em>Global Signal Intelligence</em>
  <br>
  <sub>“The world is the interface, and every news story has a place on Earth.”</sub>
</p>
