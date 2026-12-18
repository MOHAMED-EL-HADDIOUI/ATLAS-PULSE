"""Deduplication, same-event clustering, transparent ranking and verification labels."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from app.services.dedup import cluster_articles, cluster_sources, deduplicate_articles
from app.services.query_parser import parse_query
from app.services.ranking import (
    METHODOLOGY_VERSION,
    WEIGHTS,
    compute_recency,
    in_query_scope,
    score_story,
    story_sort_key,
    verification_limitations,
    verification_status,
)

NOW = datetime(2026, 6, 15, 12, 0, tzinfo=timezone.utc)


def _article(**kw):
    base = {
        "title": "Untitled report",
        "source_url": "https://example.com/a",
        "source_name": "Example",
        "source_domain": "example.com",
        "provider": "rss",
        "language": "en",
        "category": "general",
        "published_at": (NOW - timedelta(hours=2)).isoformat(),
        "summary": "A sufficiently descriptive excerpt about the reported event for readers.",
        "source_tier": 2,
    }
    base.update(kw)
    return base


def test_dedup_removes_tracking_duplicates():
    a = _article(source_url="https://news.example/story?utm_source=twitter&utm_medium=social")
    b = _article(source_url="https://news.example/story?fbclid=abc123", summary=None)
    unique, stats = deduplicate_articles([a, b])
    assert len(unique) == 1
    assert stats["duplicate_urls"] == 1
    assert stats["unique_count"] == 1
    # The more complete record (with a summary) is kept.
    assert unique[0]["summary"]


def test_dedup_merges_same_domain_near_duplicates_with_cached_list_fields():
    # Regression: provider payloads replayed from cache carry lists, not sets.
    a = _article(
        title="Casablanca tramway extension opens to passengers",
        source_url="https://lematin.example/tram-a",
        source_domain="lematin.example",
        summary="Officials inaugurated the extension on Monday morning in Casablanca.",
        providers_seen=["rss"],
        feed_ids_seen=["lematin"],
    )
    b = _article(
        title="Casablanca tramway extension opens to passengers",
        source_url="https://lematin.example/tram-b",
        source_domain="lematin.example",
        provider="gdelt",
        summary=None,
        published_at=(NOW - timedelta(hours=1)).isoformat(),
        providers_seen=["gdelt"],
    )
    unique, stats = deduplicate_articles([a, b])
    assert len(unique) == 1
    assert stats["near_duplicates"] == 1
    assert set(unique[0]["providers_seen"]) == {"rss", "gdelt"}


def test_dedup_accepts_string_or_datetime_dates():
    a = _article(title="Port upgrade announced in Casablanca", published_at=NOW - timedelta(hours=3))
    b = _article(title="Port upgrade announced in Casablanca", published_at=(NOW - timedelta(hours=2)).isoformat(), source_url="https://example.com/b")
    unique, stats = deduplicate_articles([a, b])
    assert len(unique) == 1
    assert stats["near_duplicates"] == 1


def test_clustering_groups_same_event_across_domains_and_keeps_other_events_separate():
    cas_loc = {"id": "ma-casablanca", "name": "Casablanca", "country_code": "MA", "precision": "city", "latitude": 33.57, "longitude": -7.59}
    rabat_loc = {"id": "ma-rabat", "name": "Rabat", "country_code": "MA", "precision": "city", "latitude": 34.02, "longitude": -6.84}
    a = _article(
        title="Casablanca tramway extension inaugurated by officials",
        source_url="https://lematin.example/tram", source_domain="lematin.example", source_name="Le Matin",
        location=cas_loc, country_code="MA", category="society", source_tier=1, published_at=(NOW - timedelta(hours=3)).isoformat(),
    )
    b = _article(
        title="Casablanca tramway extension inaugurated by officials",
        source_url="https://moroccotimes.example/tram", source_domain="moroccotimes.example", source_name="Morocco Times",
        location=cas_loc, country_code="MA", category="society", source_tier=2, published_at=(NOW - timedelta(hours=2)).isoformat(),
    )
    c = _article(
        title="Rabat parliament approves 2026 finance bill after debate",
        source_url="https://rabatpost.example/budget", source_domain="rabatpost.example", source_name="Rabat Post",
        location=rabat_loc, country_code="MA", category="politics", source_tier=2, published_at=(NOW - timedelta(hours=2)).isoformat(),
    )
    unique, _ = deduplicate_articles([a, b, c])
    assert len(unique) == 3
    clusters = cluster_articles(unique)
    assert len(clusters) == 2
    biggest = max(clusters, key=lambda c: len(c["members"]))
    assert len(biggest["members"]) == 2
    assert {m["source_domain"] for m in biggest["members"]} == {"lematin.example", "moroccotimes.example"}
    sources = cluster_sources(biggest["members"])
    assert len(sources) == 2
    assert {s["domain"] for s in sources} == {"lematin.example", "moroccotimes.example"}


def test_clustering_never_merges_different_cities():
    cas_loc = {"id": "ma-casablanca", "name": "Casablanca", "country_code": "MA", "precision": "city"}
    rabat_loc = {"id": "ma-rabat", "name": "Rabat", "country_code": "MA", "precision": "city"}
    a = _article(title="Officials inaugurate new tramway extension", location=cas_loc, category="society", source_url="https://a.example/1", source_domain="a.example")
    b = _article(title="Officials inaugurate new tramway extension", location=rabat_loc, category="society", source_url="https://b.example/1", source_domain="b.example")
    unique, _ = deduplicate_articles([a, b])
    clusters = cluster_articles(unique)
    assert len(clusters) == 2


def test_verification_labels_are_evidence_based():
    assert verification_status(1, [{"domain": "a.example"}]) == "unverified"
    assert verification_status(2, [{"domain": "a.example"}, {"domain": "b.example"}]) == "corroborated"
    assert verification_status(1, [{"domain": "gov.example", "official": True}]) == "official_source"
    # Duplicate domains do not count as independent corroboration.
    assert verification_status(2, [{"domain": "a.example"}, {"domain": "a.example"}]) == "unverified"
    limits = verification_limitations(
        source_count=1, sources=[{"domain": "a.example"}], location=None, status="unverified", is_demo=False, ai_method=None,
    )
    assert limits and all(isinstance(x, str) and x for x in limits)


def test_ranking_breakdown_is_documented_and_bounded():
    parsed = parse_query("top news today in Morocco", now=NOW)
    assert abs(sum(WEIGHTS.values()) - 1.0) < 1e-9
    cas_loc = {"id": "ma-casablanca", "name": "Casablanca", "country_code": "MA", "precision": "city", "latitude": 33.57, "longitude": -7.59, "confidence": 0.8}
    story = {
        "title": "Casablanca tramway extension inaugurated by officials",
        "summary": "Officials inaugurated the extension on Monday morning in Casablanca.",
        "category": "society",
        "tags": ["casablanca", "tramway"],
        "location": cas_loc,
        "country_code": "MA",
        "published_at": (NOW - timedelta(hours=2)).isoformat(),
        "updated_at": (NOW - timedelta(hours=1)).isoformat(),
        "retrieved_at": NOW.isoformat(),
        "source_count": 2,
        "independent_sources": [
            {"name": "Le Matin", "domain": "lematin.example", "tier": 1, "official": False, "published_at": (NOW - timedelta(hours=3)).isoformat()},
            {"name": "Morocco Times", "domain": "moroccotimes.example", "tier": 2, "official": False, "published_at": (NOW - timedelta(hours=2)).isoformat()},
        ],
    }
    breakdown = score_story(story, parsed)
    assert breakdown["methodology_version"] == METHODOLOGY_VERSION
    assert set(breakdown["components"]) == {"relevance", "recency", "corroboration", "source", "geographic"}
    assert abs(sum(breakdown["weights"].values()) - 1.0) < 1e-9
    for value in breakdown["components"].values():
        assert 0.0 <= value <= 1.0
    for key, w in breakdown["weights"].items():
        assert abs(breakdown["weighted"][key] - round(breakdown["components"][key] * w, 4)) < 1e-6
    assert 0.0 <= breakdown["importance_score"] <= 100.0
    assert abs(breakdown["importance_score"] - round(100 * sum(breakdown["weighted"].values()), 1)) < 1e-6
    # Strong fit for the target country.
    assert breakdown["importance_score"] > 60
    assert in_query_scope(story, parsed) is True

    paris_story = dict(story, country_code="FR", location={"id": "fr-paris", "name": "Paris", "country_code": "FR", "precision": "city"})
    assert in_query_scope(paris_story, parsed) is False


def test_recency_decays_and_sort_prefers_importance():
    parsed = parse_query("top news today in Morocco", now=NOW)
    fresh, _ = compute_recency(NOW - timedelta(minutes=30), parsed)
    older, _ = compute_recency(NOW - timedelta(hours=18), parsed)
    stale, _ = compute_recency(NOW - timedelta(hours=60), parsed)
    assert fresh > older > stale >= 0.0
    stories = [
        {"importance_score": 40.0, "updated_at": (NOW - timedelta(hours=1)).isoformat()},
        {"importance_score": 80.0, "updated_at": (NOW - timedelta(hours=5)).isoformat()},
    ]
    ordered = sorted(stories, key=lambda s: story_sort_key(s, "importance"))
    assert ordered[0]["importance_score"] == 80.0
    ordered_recency = sorted(stories, key=lambda s: story_sort_key(s, "recency"))
    assert ordered_recency[0]["importance_score"] == 40.0
