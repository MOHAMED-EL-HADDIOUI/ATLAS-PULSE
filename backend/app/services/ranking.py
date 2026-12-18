"""Transparent news ranking, source corroboration and verification labels.

Importance index methodology v1.0 (0–100):
    importance = 100 * (
        0.32 * relevance      # query topic/category/geographic fit
      + 0.22 * recency        # exponential decay from latest publication/update
      + 0.20 * corroboration  # independent publisher domains covering the event
      + 0.12 * source         # editorial-tier prior (documented in docs/METHODOLOGY.md)
      + 0.14 * geographic     # precision × confidence × query-fit of the marker
    )

This is a ranking aid, not a truth or reliability probability. Verification status
is derived only from independent-source corroboration and official-source flags.
"""
from __future__ import annotations

import math
from datetime import datetime, timezone
from typing import Any

from ..registry.catalog import category_name, get_country, get_region
from ..text import count_keyword, ensure_utc, normalize_match, parse_iso_datetime
from .classifier import matches_categories

METHODOLOGY_VERSION = "1.0"
WEIGHTS = {
    "relevance": 0.32,
    "recency": 0.22,
    "corroboration": 0.20,
    "source": 0.12,
    "geographic": 0.14,
}
PRECISION_FACTOR = {"venue": 1.0, "district": 0.98, "city": 0.95, "region": 0.72, "country": 0.48}
PRECISION_LABEL = {
    "venue": "Specific venue / address",
    "district": "Neighbourhood / district",
    "city": "City",
    "region": "Administrative region",
    "country": "Country (centroid)",
    "none": "Not established",
}


def _as_utc(value: Any) -> datetime | None:
    if isinstance(value, datetime):
        return ensure_utc(value)
    if isinstance(value, str):
        return parse_iso_datetime(value)
    return None


def target_geo_fit(country_code: str | None, location: dict[str, Any] | None, parsed: dict[str, Any]) -> tuple[float, str]:
    """How well a story's resolved event location matches the query target."""
    target = parsed.get("target_type", "global")
    if target == "global":
        return 0.80, "global scope"
    if target == "country":
        want = parsed.get("country")
        if location and country_code:
            return (1.0, "event location is inside the target country") if country_code == want else (0.0, "event location is outside the target country")
        if country_code:
            return (1.0 if country_code == want else 0.0), "country-level match"
        return 0.35, "unlocated item from a country-scoped publisher feed"
    if target == "city":
        city_loc = parsed.get("city_location") or {}
        if location:
            same_id = bool(city_loc.get("id") and location.get("id") == city_loc.get("id"))
            same_country = location.get("country_code") == (city_loc.get("country_code") or parsed.get("country"))
            same_city = normalize_match(location.get("name")) == normalize_match(parsed.get("city")) and same_country
            if same_id or same_city:
                return 1.0, "event location matches the target city"
            # District / venue geocoded within the target city (parent city from the geocoder).
            if location.get("precision") in ("district", "venue") and same_country and normalize_match(location.get("city") or "") == normalize_match(parsed.get("city")):
                return 1.0, "district/venue inside the target city"
            return 0.0, "event location is outside the target city"
        return 0.0, "no city-level location"
    if target == "region":
        region = get_region(parsed.get("region"))
        codes = set(region["country_codes"]) if region else set()
        if country_code:
            return (1.0, "event location is inside the target region") if country_code in codes else (0.0, "event location is outside the target region")
        return 0.22, "unlocated regional item"
    return 0.5, "unknown target"


def in_query_scope(article: dict[str, Any], parsed: dict[str, Any]) -> bool:
    """Hard inclusion filter: only stories that belong to the requested place/scope."""
    target = parsed.get("target_type", "global")
    loc = article.get("location")
    cc = (loc or {}).get("country_code") or article.get("country_code")
    loc_id = (loc or {}).get("id")
    precision = (loc or {}).get("precision")
    if target == "global":
        return True
    if target == "country":
        want = parsed.get("country")
        if loc:
            return cc == want
        # Unlocated items are allowed only when they come from a feed scoped to the target country.
        feed_country = article.get("feed_country")
        return bool(feed_country == want)
    if target == "city":
        city_loc = parsed.get("city_location") or {}
        if not loc:
            return False
        if city_loc.get("id") and loc_id == city_loc.get("id"):
            return True
        want_cc = city_loc.get("country_code") or parsed.get("country")
        want_city = normalize_match(parsed.get("city"))
        if cc == want_cc and normalize_match(loc.get("name")) == want_city:
            return True
        # District / venue geocoded inside the target city (parent city from geocoder address).
        if cc == want_cc and precision in ("district", "venue") and normalize_match(loc.get("city") or "") == want_city:
            return True
        return False
    if target == "region":
        region = get_region(parsed.get("region"))
        codes = set(region["country_codes"]) if region else set()
        if loc:
            return cc in codes
        # Local feeds inside the region may contribute clearly-labelled unlocated items.
        feed_country = article.get("feed_country") or article.get("publisher_country")
        return bool(feed_country and feed_country in codes)
    return True


def compute_relevance(article: dict[str, Any], parsed: dict[str, Any], target_fit: float) -> tuple[float, dict[str, Any]]:
    keywords = [normalize_match(k) for k in (parsed.get("keywords") or []) if normalize_match(k)]
    title_norm = normalize_match(article.get("title") or "")
    excerpt_norm = normalize_match(article.get("summary") or "")
    tags_norm = " ".join(article.get("tags") or []) + " " + (article.get("category") or "")
    cat_norm = normalize_match(tags_norm)
    if keywords:
        hit_sum = 0.0
        details = []
        for kw in keywords:
            in_t = count_keyword(title_norm, kw)
            in_e = count_keyword(excerpt_norm, kw)
            in_c = count_keyword(cat_norm, kw)
            val = min(1.0, (1.0 if in_t else 0.0) + (0.55 if in_e else 0.0) + (0.35 if in_c else 0.0))
            hit_sum += val
            details.append({"keyword": kw, "match": round(val, 2)})
        kw_score = hit_sum / len(keywords)
        kw_note = "mean weighted coverage of query topic terms (headline/excerpt/category)"
    else:
        kw_score = 0.75
        details = []
        kw_note = "neutral prior (query specifies no free-text topic terms)"
    requested = parsed.get("categories") or []
    if not requested:
        cat_score = 1.0
        cat_note = "no category restriction"
    else:
        if article.get("category") in requested:
            cat_score = 1.0
        elif set(requested) & set(article.get("tags") or []):
            cat_score = 0.55
        else:
            cat_score = 0.0
        cat_note = "primary category match / secondary tag match"
    relevance = 0.55 * kw_score + 0.25 * cat_score + 0.20 * target_fit
    return max(0.0, min(1.0, relevance)), {
        "keyword_score": round(kw_score, 3), "keyword_note": kw_note, "keyword_details": details[:8],
        "category_score": round(cat_score, 3), "category_note": cat_note,
        "target_score": round(target_fit, 3),
    }


def compute_recency(latest_at: datetime | None, parsed: dict[str, Any]) -> tuple[float, dict[str, Any]]:
    now = _as_utc(parsed.get("date_end")) or datetime.now(timezone.utc)
    if latest_at is None:
        return 0.0, {"half_life_hours": None, "age_hours": None}
    latest_at = ensure_utc(latest_at)
    age_hours = max(0.0, (now - latest_at).total_seconds() / 3600.0)
    window_start = _as_utc(parsed.get("date_start"))
    window_hours = max(24.0, (now - window_start).total_seconds() / 3600.0) if window_start else 168.0
    if window_hours <= 48:
        half_life = 18.0
    elif window_hours <= 24 * 10:
        half_life = 72.0
    else:
        half_life = 168.0
    score = 0.5 ** (age_hours / half_life)
    # Very old items inside long windows still get a small floor rather than zero.
    score = max(score, 0.02)
    return score, {"half_life_hours": half_life, "age_hours": round(age_hours, 2), "reference_time": now.isoformat()}


def compute_corroboration(source_count: int) -> tuple[float, str]:
    n = max(1, int(source_count))
    if n <= 1:
        return 0.0, "1 independent source"
    score = min(1.0, math.log(n) / math.log(4.0))
    return score, f"{n} independent publisher domains"


def compute_source_authority(sources: list[dict[str, Any]]) -> tuple[float, str]:
    weights = []
    for s in sources:
        tier = int(s.get("tier") or 3)
        if tier == 1:
            weights.append(1.0)
        elif tier == 2:
            weights.append(0.8)
        else:
            weights.append(0.58)
    if not weights:
        return 0.58, "publisher tier unknown"
    # Best two independent sources describe the authority supporting the cluster.
    weights.sort(reverse=True)
    top = weights[:2]
    return round(sum(top) / len(top), 4), "mean editorial-tier weight of the top two independent sources"


def compute_geographic(location: dict[str, Any] | None, target_fit: float, parsed: dict[str, Any]) -> tuple[float, dict[str, Any]]:
    if not location:
        return 0.0, {"precision_factor": 0.0, "confidence": 0.0, "target_fit": round(target_fit, 3)}
    precision = location.get("precision") or "country"
    pf = PRECISION_FACTOR.get(precision, 0.48)
    conf = float(location.get("confidence") or 0.5)
    # For explicit targets, geographic score is driven by fit; for global, by precision.
    target = parsed.get("target_type", "global")
    fit_component = target_fit if target != "global" else 0.75
    geo = (0.5 * pf + 0.3 * conf + 0.2 * fit_component) * (0.35 + 0.65 * fit_component)
    return max(0.0, min(1.0, geo)), {"precision_factor": pf, "confidence": round(conf, 3), "target_fit": round(target_fit, 3)}


def verification_status(source_count: int, sources: list[dict[str, Any]], is_demo: bool = False) -> str:
    n = len({s.get("domain") or s.get("name") for s in sources}) or source_count
    if n >= 2:
        return "corroborated"
    if any(s.get("official") for s in sources):
        return "official_source"
    return "unverified"


def verification_limitations(
    *, source_count: int, sources: list[dict[str, Any]], location: dict[str, Any] | None,
    status: str, is_demo: bool, ai_method: str | None = None,
) -> list[str]:
    notes: list[str] = []
    if is_demo:
        notes.append("DEMO SAMPLE: this record is synthetic and exists only to demonstrate the interface — it is not reporting.")
    domains = {s.get("domain") or s.get("name") for s in sources}
    if len(domains) <= 1:
        notes.append("Single-source report: corroboration_count=0; it has not been independently corroborated in the retrieved coverage.")
    else:
        notes.append(
            f"Corroboration means {len(domains)} distinct publisher domains in the retrieved coverage report a matching event; it is not an editorial confirmation of every claim."
        )
    if any(s.get("official") for s in sources) and len(domains) <= 1:
        notes.append("This is a primary/official source statement; ATLAS PULSE relays the claim and does not independently verify it.")
    for s in sources:
        if s.get("state_affiliated"):
            notes.append(f"Includes a state-affiliated outlet ({s.get('name')}); its reporting is attributed but not counted as independent verification on its own.")
            break
    unrated = [s.get("name") for s in sources if int(s.get("tier") or 3) >= 3]
    if unrated:
        notes.append(f"Publisher not in the editorial-tier registry: {', '.join(str(u) for u in unrated[:2])}. Treated as unrated (tier 3).")
    if location is None:
        notes.append("Event location could not be established from the retrieved evidence; shown in Unlocated reporting without a map pin.")
    else:
        precision = location.get("precision")
        src = location.get("source") or ""
        if precision == "country":
            if src.startswith("provider_query_match"):
                notes.append("Country location comes from a search-provider query match, not from a place named in the retrieved headline/excerpt.")
            else:
                notes.append("Only country-level location was established; the marker is the country centroid, not an exact event site and not automatically the capital.")
        elif precision == "region":
            notes.append("Region-level location: the marker is an administrative reference point, not an exact event coordinate.")
        if float(location.get("confidence") or 0) < 0.55:
            notes.append("Low-moderate location confidence: the location basis relies on contextual evidence rather than a direct dateline.")
        if src.startswith("openstreetmap"):
            notes.append("Location geocoded via OpenStreetMap Nominatim; coordinates © OpenStreetMap contributors (ODbL).")
    if ai_method == "llm":
        notes.append("AI-generated synthesis is labelled separately from reported facts and is not independent verification.")
    elif ai_method in ("extractive", "headline_only"):
        notes.append("No AI model was used for this summary; it contains verbatim source excerpts or headline-only text.")
    notes.append("Verification status reflects retrieval corroboration only; ATLAS PULSE is not an editorial verification desk.")
    return notes


def score_article_components(
    article: dict[str, Any], parsed: dict[str, Any], *, independent_sources: list[dict[str, Any]],
    target_fit: float | None = None,
) -> dict[str, Any]:
    loc = article.get("location")
    cc = (loc or {}).get("country_code") or article.get("country_code")
    if target_fit is None:
        target_fit, _ = target_geo_fit(cc, loc, parsed)
    relevance, rel_detail = compute_relevance(article, parsed, target_fit)
    latest = _as_utc(article.get("updated_at")) or _as_utc(article.get("published_at")) or _as_utc(article.get("retrieved_at"))
    recency, rec_detail = compute_recency(latest, parsed)
    corroboration, corr_note = compute_corroboration(len(independent_sources) or 1)
    source_score, source_note = compute_source_authority(independent_sources)
    geographic, geo_detail = compute_geographic(loc, target_fit, parsed)
    components = {
        "relevance": round(relevance, 4),
        "recency": round(recency, 4),
        "corroboration": round(corroboration, 4),
        "source": round(source_score, 4),
        "geographic": round(geographic, 4),
    }
    weighted = {k: round(components[k] * WEIGHTS[k], 4) for k in WEIGHTS}
    total = round(100.0 * sum(weighted.values()), 1)
    _, fit_note = target_geo_fit(cc, loc, parsed)
    return {
        "methodology_version": METHODOLOGY_VERSION,
        "importance_score": total,
        "components": components,
        "weights": WEIGHTS,
        "weighted": weighted,
        "notes": {
            "relevance": rel_detail,
            "recency": {**rec_detail, "basis": "latest of publication / update time; exponential decay with window-appropriate half-life"},
            "corroboration": corr_note,
            "source": source_note,
            "geographic": {**geo_detail, "target_fit_note": fit_note},
            "scale": "0–100 ranking index. Higher means more relevant, fresher, better-corroborated and more precisely located. It is not a probability of truth.",
        },
    }


def score_story(story: dict[str, Any], parsed: dict[str, Any]) -> dict[str, Any]:
    """Compute importance breakdown for a story dict (with independent_sources populated)."""
    loc = story.get("location")
    cc = story.get("country_code") or ((loc or {}).get("country_code"))
    target_fit, fit_note = target_geo_fit(cc, loc, parsed)
    relevance, rel_detail = compute_relevance(story, parsed, target_fit)
    latest = _as_utc(story.get("updated_at")) or _as_utc(story.get("published_at")) or _as_utc(story.get("retrieved_at"))
    recency, rec_detail = compute_recency(latest, parsed)
    independent = story.get("independent_sources") or []
    corroboration, corr_note = compute_corroboration(len(independent) or story.get("source_count") or 1)
    source_score, source_note = compute_source_authority(independent)
    geographic, geo_detail = compute_geographic(loc, target_fit, parsed)
    components = {
        "relevance": round(relevance, 4),
        "recency": round(recency, 4),
        "corroboration": round(corroboration, 4),
        "source": round(source_score, 4),
        "geographic": round(geographic, 4),
    }
    weighted = {k: round(components[k] * WEIGHTS[k], 4) for k in WEIGHTS}
    total = round(100.0 * sum(weighted.values()), 1)
    return {
        "methodology_version": METHODOLOGY_VERSION,
        "importance_score": total,
        "components": components,
        "weights": WEIGHTS,
        "weighted": weighted,
        "notes": {
            "relevance": rel_detail,
            "recency": {**rec_detail, "basis": "latest of publication/update time; exponential decay with window-appropriate half-life"},
            "corroboration": corr_note,
            "source": source_note,
            "geographic": {**geo_detail, "target_fit_note": fit_note},
            "scale": "0–100 ranking index. Higher means more relevant, fresher, better-corroborated and more precisely located. It is not a probability of truth.",
        },
    }


def story_sort_key(story: dict[str, Any], sort: str):
    published = _as_utc(story.get("published_at")) or datetime.min.replace(tzinfo=timezone.utc)
    latest = _as_utc(story.get("updated_at")) or published
    if sort == "recency":
        return (-latest.timestamp(), -float(story.get("importance_score") or 0))
    return (-float(story.get("importance_score") or 0), -latest.timestamp())
