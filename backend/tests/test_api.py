"""API integration tests (demo mode, isolated SQLite database, no external network)."""
from __future__ import annotations

from conftest import read_sse

EXPECTED_SSE = [
    "search_started",
    "provider_started",
    "articles_received",
    "articles_deduplicated",
    "locations_extracted",
    "geocoding_completed",
    "stories_ranked",
    "synthesis_completed",
    "search_completed",
]


def _start_and_collect(client, query: str):
    resp = client.post("/api/news/search", json={"query": query, "force_refresh": True})
    assert resp.status_code == 202, resp.text
    started = resp.json()
    assert started["stream_url"].endswith(f"/api/news/search/{started['search_id']}/stream")
    events = read_sse(client, started["stream_url"])
    return started, events


def test_health_reports_demo_mode_and_capabilities(client):
    r = client.get("/api/health")
    assert r.status_code == 200
    data = r.json()
    assert data["status"] in ("ok", "healthy")
    assert data["demo_mode"] is True
    caps = data["capabilities"]
    assert "demo" in caps["providers_enabled"]
    assert caps["database"]["connected"] is True
    assert caps["geocoder"]["gazetteer"]["loaded"] is True


def test_countries_registry_and_regions(client):
    r = client.get("/api/countries")
    assert r.status_code == 200
    data = r.json()
    assert data["count"] >= 200
    codes = {c["code"] for c in data["countries"]}
    assert {"MA", "FR", "US", "JP", "BR", "SA", "EG", "NG", "KE"} <= codes
    ma = next(c for c in data["countries"] if c["code"] == "MA")
    assert ma["name"] == "Morocco"
    assert ma["timezone"] == "Africa/Casablanca"
    assert ma["translations"]["ara"] == "المغرب"
    assert len(ma["centroid"]) == 2 and isinstance(ma["flag"], str)
    region_keys = {reg["key"] for reg in data["regions"]}
    assert {"global", "africa", "middle-east", "europe", "asia"} <= region_keys

    single = client.get("/api/countries/ma")
    assert single.status_code == 200
    assert single.json()["country"]["code"] == "MA" if "country" in single.json() else single.json()["code"] == "MA"
    assert client.get("/api/countries/ZZ").status_code == 404

    filtered = client.get("/api/countries", params={"q": "morocco"}).json()
    assert filtered["count"] >= 1 and any(c["code"] == "MA" for c in filtered["countries"])
    by_region = client.get("/api/countries", params={"region": "africa", "with_stats": False}).json()
    assert by_region["count"] >= 40 and any(c["code"] == "MA" for c in by_region["countries"])
    assert client.get("/api/countries", params={"region": "atlantis"}).status_code == 404


def test_demo_search_streams_pipeline_events_and_returns_located_stories(client):
    started, events = _start_and_collect(client, "Give me the top news today in Morocco.")
    parsed = started["parsed_query"]
    assert parsed["country"] == "MA"
    assert parsed["date_range"] == "today"
    assert parsed["timezone"] == "Africa/Casablanca"
    names = [e["event"] for e in events]
    for expected in EXPECTED_SSE:
        assert expected in names, f"missing {expected} in {names}"
    assert names[0] == "search_started"
    assert names[-1] == "search_completed"
    final = events[-1]["data"]
    assert final["is_demo"] is True
    assert len(final["stories"]) >= 3
    for story in final["stories"]:
        assert story["is_demo"] is True
        loc = story["location"]
        assert loc is not None and loc["country_code"] == "MA"
        # Never default every Moroccan story to the capital.
        assert len({s["location"]["name"] for s in final["stories"]}) >= 2
        assert story["source_name"].startswith("DEMO")
        assert story["verification_status"] in ("corroborated", "official_source", "unverified")
        assert story["ai_summary"]["disclaimer"]
    check = {e["event"]: e["data"] for e in events if e["event"] in ("articles_deduplicated", "locations_extracted", "stories_ranked")}
    assert check["articles_deduplicated"]["unique_count"] >= 3
    assert check["locations_extracted"]["located"] >= 3
    assert check["stories_ranked"]["count"] == len(final["stories"]) + len(final["unlocated_stories"])


def test_search_status_story_detail_sources_location_and_timeline(client):
    started, events = _start_and_collect(client, "Give me the top news today in Morocco.")
    sid = started["search_id"]
    result = events[-1]["data"]

    status = client.get(f"/api/news/search/{sid}")
    assert status.status_code == 200
    body = status.json()
    assert body["status"] == "completed"
    assert body["result"]["search_id"] == sid

    story = next(s for s in result["stories"] if s["location"]["name"] == "Casablanca")
    detail = client.get(f"/api/news/{story['id']}")
    assert detail.status_code == 200
    d = detail.json()
    assert d["story"]["id"] == story["id"]
    assert d["map_preview"]["latitude"] == story["location"]["latitude"]
    assert d["map_preview"]["precision_label"]
    assert "weights" in d["methodology"] or "importance" in d["methodology"] or isinstance(d["methodology"], dict)
    assert isinstance(d["related_stories"], list)

    sources = client.get(f"/api/news/{story['id']}/sources")
    assert sources.status_code == 200
    s = sources.json()
    assert s["story_id"] == story["id"]
    assert len(s["articles"]) >= 1
    assert s["articles"][0]["source_url"].startswith("http")
    assert s["attribution_note"]
    assert s["verification_status"] == story["verification_status"]

    loc_id = story["location"]["id"]
    loc_news = client.get(f"/api/locations/{loc_id}/news", params={"date_range": "last_7_days"})
    assert loc_news.status_code == 200
    ln = loc_news.json()
    assert ln["count"] >= 1
    assert all(x["location"]["id"] == loc_id for x in ln["stories"])
    assert ln["is_demo"] is True

    tl = client.get("/api/timeline", params={"search_id": sid})
    assert tl.status_code == 200
    t = tl.json()
    assert t["search_id"] == sid
    assert t["timeline"]["points"]

    missing = client.get("/api/news/does-not-exist")
    assert missing.status_code == 404
    assert client.get("/api/locations/unknown-place/news").status_code == 404
    assert client.get("/api/search-not-a-route").status_code == 404


def test_city_region_global_and_country_endpoints(client):
    # City query
    started, events = _start_and_collect(client, "What's happening in Casablanca right now?")
    assert started["parsed_query"]["city"] == "Casablanca"
    assert started["parsed_query"]["target_type"] == "city"
    final = events[-1]["data"]
    assert len(final["stories"]) >= 2
    for s in final["stories"]:
        loc = s["location"]
        assert loc["country_code"] == "MA"
        assert loc["name"] == "Casablanca" or loc.get("city") == "Casablanca"

    # Region query (Africa) — only African demo locations should remain.
    started, events = _start_and_collect(client, "Find major events happening in Africa.")
    assert started["parsed_query"]["region"] == "africa"
    final = events[-1]["data"]
    assert len(final["stories"]) >= 3
    african = {"MA", "NG", "KE", "ZA", "EG"}
    assert all(s["country_code"] in african for s in final["stories"] + final["unlocated_stories"])
    assert all("Paris" not in s["title"] for s in final["stories"] + final["unlocated_stories"])

    # Global search endpoint (GET)
    g = client.get("/api/news/global", params={"date_range": "last_7_days", "limit": 30})
    assert g.status_code == 200
    gd = g.json()
    assert gd["parsed_query"]["target_type"] == "global"
    assert len(gd["stories"]) >= 10
    assert gd["timeline"]["points"]
    assert gd["is_demo"] is True

    # Country news endpoint (GET) for another country — proves generic architecture.
    fr = client.get("/api/countries/FR/news", params={"date_range": "last_7_days", "limit": 20})
    assert fr.status_code == 200
    frd = fr.json()
    assert frd["parsed_query"]["country"] == "FR"
    assert all(s["country_code"] == "FR" for s in frd["stories"] + frd["unlocated_stories"])
    assert all("Casablanca" not in s["title"] for s in frd["stories"])

    stats = client.get("/api/countries/MA/statistics", params={"date_range": "last_7_days"})
    assert stats.status_code == 200
    sd = stats.json()
    assert sd["country"]["code"] == "MA"
    assert sd["distinct_stories"] >= 3
    assert sd["has_data"] is True
    assert len(sd["major_cities"]) >= 5
    assert any(city["name"] == "Casablanca" for city in sd["major_cities"])
    assert sd["statistics"]["total_stories"] >= 3
    assert "not a census" in sd["coverage_note"]
    assert client.get("/api/countries/MA/statistics", params={"date_range": "bogus"}).status_code == 422


def test_providers_status_and_validation_errors(client):
    ps = client.get("/api/providers/status")
    assert ps.status_code == 200
    data = ps.json()
    assert data["demo_mode"] is True
    names = {p["name"] for p in data["providers"]}
    assert {"gdelt", "rss", "official", "demo"} <= names
    assert data["llm"]["enabled"] is False
    assert data["llm"]["mode"] == "deterministic_extractive"
    assert "backend" in data["cache"]

    assert client.post("/api/news/search", json={"query": "   "}).status_code == 422
    assert client.post("/api/news/search", json={}).status_code == 422
    assert client.get("/api/news/search/unknown-id").status_code == 404
    assert client.delete("/api/news/search/unknown-id").status_code in (200, 404)
    assert client.get("/api/countries/MA/news", params={"date_range": "nope"}).status_code == 422
    assert client.get("/api/news/global", params={"limit": 1}).status_code == 422
