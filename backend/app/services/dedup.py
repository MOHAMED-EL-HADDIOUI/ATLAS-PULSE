"""URL/title deduplication and conservative same-event story clustering."""
from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timedelta, timezone
from typing import Any

from ..text import (
    ensure_utc,
    canonicalize_url,
    detect_language,
    domain_of,
    extract_numbers,
    iso_utc,
    jaccard,
    parse_iso_datetime,
    stable_id,
    title_similarity,
    title_tokens,
)

DEDUP_WINDOW = timedelta(days=5)
CROSS_LANGUAGE_WINDOW = timedelta(hours=30)


def _pub(article: dict[str, Any]) -> datetime:
    return parse_iso_datetime(article.get("published_at")) or parse_iso_datetime(article.get("retrieved_at")) or datetime.now(timezone.utc)


def _domain(article: dict[str, Any]) -> str:
    return (article.get("source_domain") or domain_of(article.get("source_url")) or "").lower()


def _completeness(article: dict[str, Any]) -> tuple:
    tier_weight = {1: 3, 2: 2, 3: 1}.get(article.get("source_tier") or 3, 1)
    published = ensure_utc(article.get("published_at"))
    return (
        1 if article.get("summary") else 0,
        1 if published else 0,
        tier_weight,
        -published.timestamp() if published else float("-inf"),
    )


def _merge_articles(keep: dict[str, Any], other: dict[str, Any]) -> dict[str, Any]:
    """Merge missing fields from a duplicate into the kept record."""
    for field in ("summary", "image_url", "published_at", "updated_at", "location", "location_id", "country_code"):
        if not keep.get(field) and other.get(field):
            keep[field] = other[field]
    keep.setdefault("alt_sources", [])
    alt = {"source_name": other.get("source_name"), "source_url": other.get("source_url"), "provider": other.get("provider"), "feed_id": other.get("feed_id")}
    if alt not in keep["alt_sources"]:
        keep["alt_sources"].append(alt)
    # Cached provider payloads are JSON, so these collections arrive as lists.
    keep["providers_seen"] = set(keep.get("providers_seen") or set())
    if keep.get("provider"):
        keep["providers_seen"].add(keep["provider"])
    if other.get("provider"):
        keep["providers_seen"].add(other["provider"])
    feed_ids = list(keep.get("feed_ids_seen") or [])
    if other.get("feed_id") and other["feed_id"] not in feed_ids:
        feed_ids.append(other["feed_id"])
    keep["feed_ids_seen"] = feed_ids
    keep.setdefault("alt_sources", [])
    return keep


def deduplicate_articles(articles: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], dict[str, int]]:
    """Remove duplicate URLs and near-identical same-domain copies.

    Returns (unique_articles, stats). Each unique article receives a stable `id`.
    """
    raw_count = len(articles)
    by_url: dict[str, dict[str, Any]] = {}
    url_dupes = 0
    for art in articles:
        canonical = canonicalize_url(art.get("source_url")) or art.get("source_url") or ""
        art["canonical_url"] = canonical
        art["source_url"] = canonical or art.get("source_url")
        if not art.get("source_domain"):
            art["source_domain"] = domain_of(canonical)
        if canonical in by_url:
            url_dupes += 1
            existing = by_url[canonical]
            if _completeness(art) > _completeness(existing):
                art = _merge_articles(art, existing)
                by_url[canonical] = art
            else:
                _merge_articles(existing, art)
        else:
            by_url[canonical] = art

    unique = list(by_url.values())
    # Near-identical copies on the same domain (different URLs) are folded together.
    near_dupes = 0
    kept: list[dict[str, Any]] = []
    by_domain: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for art in sorted(unique, key=lambda a: (a.get("published_at") is None, -( _pub(a).timestamp() ))):
        dom = _domain(art)
        merged = False
        for other in by_domain[dom]:
            if abs((_pub(art) - _pub(other)).total_seconds()) <= 48 * 3600 and title_similarity(art.get("title", ""), other.get("title", "")) >= 0.93:
                _merge_articles(other, art)
                near_dupes += 1
                merged = True
                break
        if not merged:
            by_domain[dom].append(art)
            kept.append(art)

    for art in kept:
        art["id"] = art.get("id") or ("art_" + stable_id("article", art.get("canonical_url") or art.get("source_url") or art.get("title", ""), length=22))
        # Normalise helper collections
        providers = set(art.get("providers_seen") or [])
        if art.get("provider"):
            providers.add(art["provider"])
        art["providers_seen"] = sorted(providers)
        art["feed_ids_seen"] = sorted(set(art.get("feed_ids_seen") or ([art["feed_id"]] if art.get("feed_id") else [])))
    stats = {
        "raw_count": raw_count,
        "unique_count": len(kept),
        "duplicate_urls": url_dupes,
        "near_duplicates": near_dupes,
        "removed": raw_count - len(kept),
    }
    return kept, stats


def _location_level(art: dict[str, Any]) -> tuple[str | None, str | None, str | None]:
    loc = art.get("location") or {}
    return loc.get("id"), loc.get("country_code") or art.get("country_code"), loc.get("precision")


def _locations_conflict(a: dict[str, Any], b: dict[str, Any]) -> bool:
    la, ca, pa = _location_level(a)
    lb, cb, pb = _location_level(b)
    if la and lb:
        if la == lb:
            return False
        # Two different cities/districts are different places: never merge.
        a_fine = pa in ("city", "district", "venue")
        b_fine = pb in ("city", "district", "venue")
        if a_fine and b_fine:
            return True
        # One is coarser (country/region): conflict only when countries differ.
        if ca and cb and ca != cb:
            return True
        return False
    if ca and cb and ca != cb:
        # Both have a country (one may be provider-hinted) and they differ.
        return True
    return False


def _same_event(a: dict[str, Any], b: dict[str, Any]) -> tuple[bool, float]:
    if a.get("canonical_url") and a.get("canonical_url") == b.get("canonical_url"):
        return True, 1.0
    da, db = _pub(a), _pub(b)
    dt = abs((da - db).total_seconds())
    if dt > DEDUP_WINDOW.total_seconds():
        return False, 0.0
    if _locations_conflict(a, b):
        return False, 0.0
    sim = title_similarity(a.get("title", ""), b.get("title", ""))
    same_loc = bool(a.get("location") and b.get("location") and a["location"].get("id") == b["location"].get("id"))
    same_domain = _domain(a) and _domain(a) == _domain(b)
    lang_a, lang_b = (a.get("language") or "en")[:2], (b.get("language") or "en")[:2]
    if lang_a != lang_b:
        # Cross-language dedup only on shared proper tokens / numbers at high similarity.
        shared_nums = extract_numbers(a.get("title", "")) & extract_numbers(b.get("title", ""))
        toks = title_tokens(a.get("title", "")) & title_tokens(b.get("title", ""))
        if dt <= CROSS_LANGUAGE_WINDOW.total_seconds() and sim >= 0.8 and (shared_nums or len(toks) >= 2):
            return True, sim
        return False, 0.0

    threshold = 0.58 if same_loc else 0.68
    if same_domain:
        threshold = 0.55
    # Same country, same event reported from two cities? Titles nearly identical still merge.
    if sim >= threshold:
        # Guard against template/sports-score collisions: require some shared content token.
        ta, tb = title_tokens(a.get("title", "")), title_tokens(b.get("title", ""))
        if jaccard(ta, tb) >= 0.42 or (same_loc and sim >= threshold):
            return True, sim
    # Strong location + category + fresh window + shared numbers as an additional signal,
    # but only for high title overlap; never merge on location alone.
    return False, sim


def cluster_articles(articles: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Group unique articles into conservative same-event story clusters.

    Returns clusters shaped as:
      {cluster_id, members: [article,...], anchor: article, title_sim_max: float}
    """
    ordered = sorted(articles, key=lambda a: (a.get("published_at") is None, _pub(a)))
    clusters: list[dict[str, Any]] = []
    for art in ordered:
        best_cluster: dict[str, Any] | None = None
        best_sim = 0.0
        for cluster in clusters:
            for member in cluster["members"]:
                ok, sim = _same_event(art, member)
                if ok and sim > best_sim:
                    best_sim = sim
                    best_cluster = cluster
                    if sim == 1.0:
                        break
            if best_sim == 1.0:
                break
        if best_cluster is not None:
            best_cluster["members"].append(art)
            best_cluster["max_sim"] = max(best_cluster.get("max_sim", 0.0), best_sim)
        else:
            clusters.append({"members": [art], "max_sim": 1.0})

    out: list[dict[str, Any]] = []
    for cluster in clusters:
        members = cluster["members"]
        # Primary article: prefer tier-1, complete, and earliest reporting.
        def primary_key(a: dict[str, Any]):
            tier = a.get("source_tier") or 3
            has_sum = 1 if a.get("summary") else 0
            return (has_sum, -tier, -_pub(a).timestamp())

        primary = max(members, key=primary_key)
        earliest = min(_pub(a) for a in members)
        cluster_id = "st_" + stable_id("story", primary.get("canonical_url") or primary.get("id") or primary.get("title", ""), length=22)
        out.append({
            "cluster_id": cluster_id,
            "members": sorted(members, key=lambda a: _pub(a)),
            "primary": primary,
            "earliest_published_at": earliest,
            "max_sim": cluster.get("max_sim", 1.0),
        })
    return out


def cluster_sources(members: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Distinct independent reporting sources (one row per domain)."""
    by_domain: dict[str, dict[str, Any]] = {}
    for art in sorted(members, key=lambda a: _pub(a)):
        dom = _domain(art) or f"source:{art.get('source_name', 'unknown')}"
        if dom not in by_domain:
            by_domain[dom] = {
                "name": art.get("source_name") or dom,
                "domain": dom,
                "title": art.get("title"),
                "url": art.get("source_url"),
                "published_at": iso_utc(art.get("published_at")),
                "language": art.get("language"),
                "provider": art.get("provider"),
                "tier": art.get("source_tier") or 3,
                "official": bool(art.get("feed_official") or art.get("source_official")),
                "article_id": art.get("id"),
            }
    return sorted(by_domain.values(), key=lambda s: (-(s.get("official") and 1 or 0), s.get("tier") or 3, s.get("published_at") or ""))
