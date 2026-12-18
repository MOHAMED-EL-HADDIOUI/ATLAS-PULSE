"""Timeline bucketing and retrieval statistics (never inferred or padded)."""
from __future__ import annotations

import math
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from typing import Any

from ..text import iso_utc, parse_iso_datetime

BUCKET_STEPS = [1800, 3600, 7200, 14400, 21600, 43200, 86400, 172800, 259200, 604800]

_PRECISION_LABELS = {
    "venue": "Venue", "district": "District", "city": "City", "region": "Region", "country": "Country",
}


def choose_bucket_seconds(start: datetime, end: datetime) -> int:
    span = max(3600.0, (end - start).total_seconds())
    for step in BUCKET_STEPS:
        if math.ceil(span / step) <= 36:
            return step
    return 604800


def _granularity_label(seconds: int) -> str:
    return {1800: "30m", 3600: "1h", 7200: "2h", 14400: "4h", 21600: "6h", 43200: "12h", 86400: "1d", 172800: "2d", 259200: "3d", 604800: "7d"}.get(seconds, f"{seconds}s")


def story_time(story: dict[str, Any]) -> datetime | None:
    return (
        parse_iso_datetime(story.get("published_at"))
        or parse_iso_datetime(story.get("retrieved_at"))
        or parse_iso_datetime(story.get("latest_at"))
    )


def build_timeline(stories: list[dict[str, Any]], parsed: dict[str, Any]) -> dict[str, Any]:
    start = parse_iso_datetime(parsed.get("date_start")) or (datetime.now(timezone.utc) - timedelta(days=7))
    end = parse_iso_datetime(parsed.get("date_end")) or datetime.now(timezone.utc)
    if end <= start:
        end = start + timedelta(hours=1)
    step = choose_bucket_seconds(start, end)
    aligned_start = start.replace(minute=0, second=0, microsecond=0)
    if step >= 3600 and step % 3600 == 0:
        aligned_start = start.replace(minute=0, second=0, microsecond=0)
        # Align to step boundary in UTC from midnight.
        day_start = aligned_start.replace(hour=0)
        delta_steps = int((aligned_start - day_start).total_seconds() // step)
        aligned_start = day_start + timedelta(seconds=delta_steps * step)
    else:
        aligned_start = start.replace(second=0, microsecond=0)
        aligned_start = aligned_start - timedelta(seconds=aligned_start.minute * 60 % step)
    n_buckets = int(math.ceil((end - aligned_start).total_seconds() / step))
    n_buckets = max(1, min(n_buckets, 80))
    points = []
    index: list[tuple[datetime, datetime]] = []
    for i in range(n_buckets):
        b_start = aligned_start + timedelta(seconds=i * step)
        b_end = b_start + timedelta(seconds=step)
        index.append((b_start, b_end))
        points.append({
            "start": iso_utc(b_start), "end": iso_utc(b_end), "count": 0, "located": 0, "story_ids": [],
        })
    for story in stories:
        t = story_time(story)
        if t is None:
            continue
        if t < aligned_start:
            idx = 0
        else:
            idx = int((t - aligned_start).total_seconds() // step)
        if idx >= n_buckets:
            idx = n_buckets - 1
        points[idx]["count"] += 1
        if story.get("location"):
            points[idx]["located"] += 1
        points[idx]["story_ids"].append(story.get("id"))
    return {
        "granularity": _granularity_label(step),
        "bucket_seconds": step,
        "start": iso_utc(aligned_start),
        "end": iso_utc(aligned_start + timedelta(seconds=n_buckets * step)),
        "window_start": iso_utc(start),
        "window_end": iso_utc(end),
        "timezone": parsed.get("timezone", "UTC"),
        "total_stories": len(stories),
        "points": points,
    }


def story_latest_at(story: dict[str, Any]) -> datetime | None:
    return (
        parse_iso_datetime(story.get("updated_at"))
        or parse_iso_datetime(story.get("published_at"))
        or parse_iso_datetime(story.get("retrieved_at"))
    )


def build_statistics(
    stories: list[dict[str, Any]], *,
    raw_articles: int = 0, unique_articles: int = 0, duplicates_removed: int = 0,
) -> dict[str, Any]:
    located = [s for s in stories if s.get("location")]
    unlocated = [s for s in stories if not s.get("location")]
    cats: Counter[str] = Counter()
    locs: dict[str, dict[str, Any]] = {}
    sources: dict[str, dict[str, Any]] = {}
    languages: Counter[str] = Counter()
    countries: Counter[str] = Counter()
    precisions: Counter[str] = Counter()
    statuses: Counter[str] = Counter()
    latest: datetime | None = None
    earliest: datetime | None = None

    for s in stories:
        cat = s.get("category") or "general"
        cats[cat] += 1
        languages[s.get("language") or "und"] += 1
        statuses[s.get("verification_status") or "unverified"] += 1
        loc = s.get("location")
        if loc:
            cc = loc.get("country_code") or s.get("country_code")
            if cc:
                countries[cc] += 1
            precisions[loc.get("precision") or "country"] += 1
            lid = loc.get("id") or f"{loc.get('name')}"
            entry = locs.setdefault(lid, {
                "location_id": lid, "name": loc.get("name"), "country_code": cc,
                "admin1": loc.get("admin1"), "latitude": loc.get("latitude"), "longitude": loc.get("longitude"),
                "precision": loc.get("precision"), "story_count": 0,
            })
            entry["story_count"] += 1
        for src in s.get("independent_sources") or []:
            dom = src.get("domain") or src.get("name") or "unknown"
            se = sources.setdefault(dom, {
                "name": src.get("name") or dom, "domain": dom, "story_count": 0,
                "tier": src.get("tier") or 3, "official": bool(src.get("official")),
            })
            se["story_count"] += 1
            if (src.get("tier") or 3) < (se.get("tier") or 3):
                se["tier"] = src.get("tier")
        for ts in (story_time(s), story_latest_at(s)):
            if ts:
                if latest is None or ts > latest:
                    latest = ts
                if earliest is None or ts < earliest:
                    earliest = ts

    from ..registry.catalog import categories as category_defs

    cat_defs = category_defs()
    top_categories = [
        {"key": k, "name": cat_defs.get(k, {}).get("name", k.title()), "count": v}
        for k, v in sorted(cats.items(), key=lambda kv: (-kv[1], kv[0]))
    ]
    top_locations = sorted(locs.values(), key=lambda x: (-x["story_count"], -(x.get("latitude") or 0)))
    source_list = sorted(sources.values(), key=lambda x: (-x["story_count"], x["name"]))
    distinct_sources = len(sources)
    top_source_share = round(max((s["story_count"] for s in sources.values()), default=0) / len(stories), 3) if stories else 0.0
    corroborated = sum(1 for s in stories if s.get("verification_status") == "corroborated")
    official = sum(1 for s in stories if s.get("verification_status") == "official_source")
    city_precision = sum(1 for s in located if s.get("location", {}).get("precision") in ("city", "district", "venue"))
    return {
        "total_stories": len(stories),
        "located_stories": len(located),
        "unlocated_stories": len(unlocated),
        "located_percentage": round(100.0 * len(located) / len(stories), 1) if stories else 0.0,
        "city_precision_stories": city_precision,
        "region_precision_stories": sum(1 for s in located if s.get("location", {}).get("precision") == "region"),
        "country_precision_stories": sum(1 for s in located if s.get("location", {}).get("precision") == "country"),
        "raw_articles": raw_articles,
        "unique_articles": unique_articles,
        "duplicates_removed": duplicates_removed,
        "source_count": distinct_sources,
        "sources": source_list[:20],
        "source_diversity": {"distinct_domains": distinct_sources, "top_source_share": top_source_share},
        "top_categories": top_categories,
        "categories": top_categories,
        "top_locations": top_locations[:20],
        "languages": [{"language": k, "count": v} for k, v in languages.most_common()],
        "countries": [{"country_code": k, "count": v} for k, v in countries.most_common()],
        "precision_distribution": [{"precision": k, "label": _PRECISION_LABELS.get(k, k), "count": v} for k, v in precisions.most_common()],
        "verification": {
            "corroborated_stories": corroborated,
            "official_source_stories": official,
            "unverified_stories": max(0, len(stories) - corroborated - official),
            "status_counts": dict(statuses),
        },
        "corroborated_stories": corroborated,
        "single_source_stories": max(0, len(stories) - corroborated),
        "latest_update": iso_utc(latest),
        "earliest_timestamp": iso_utc(earliest),
    }
