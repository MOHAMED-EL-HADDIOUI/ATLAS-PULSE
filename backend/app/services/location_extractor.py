"""Event-location extraction: from article evidence to a verified gazetteer record.

Rules implemented here:
  * publisher names / domains / headquarters never become event locations;
  * only place mentions in the article evidence (or an explicit search-query match
    for that place) can produce a marker;
  * exact city > district > region > country; country markers use the country
    centroid from Natural Earth, never the capital by default;
  * ambiguous homonyms without context are left unlocated;
  * LLM-suggested place names are re-validated against the text and resolved by
    the geocoder — model output never supplies coordinates.
"""
from __future__ import annotations

import re
from typing import Any

from ..config import Settings
from ..registry.catalog import get_country, get_region
from ..registry.gazetteer import (
    admin1_to_location,
    city_to_location,
    country_marker_location,
    get_gazetteer,
)
from ..text import (
    SOFT_BLOCKED_PLACE_ALIASES,
    clean_text,
    domain_of,
    normalize_match,
    truncate,
)
from .geocoder import Geocoder

_PRECISION_RANK = {"venue": 5, "district": 4, "city": 3, "region": 2, "country": 1}

_LOCATIVE_TOKENS = {
    "in", "at", "near", "from", "to", "of", "outside", "inside", "around", "across", "through", "toward", "towards",
    "visit", "visits", "visited", "visiting", "arrive", "arrived", "arrives", "arriving", "leave", "leaves", "left",
    "leaving", "based", "located", "situated", "nearby", "downtown", "greater",
    "في", "ب", "بال", "من", "الى", "نحو", "قرب", "وسط", "داخل", "خارج", "عند", "بمحافظة", "بمدينة", "بمدينه",
    "لمدينة", "لمدينه", "مدينة", "مدينه", "محافظة", "محافظه", "ولاية", "ولایه", "جهة", "اقليم", "إقليم", "ضواحي", "ضاحيه", "ضاحية",
    "a", "en", "à", "au", "aux", "vers", "pres", "près", "dans", "sur", "depuis", "jusqua", "jusqu",
}


def _has_locative_before(text: str, alias: str) -> bool:
    """True if the matched alias is immediately preceded by a locative preposition."""
    tokens = normalize_match(text or "").split()
    at = alias.split()
    n = len(at)
    if not at or len(tokens) < n + 1:
        return False
    for i in range(1, len(tokens) - n + 1):
        if tokens[i:i + n] == at and tokens[i - 1] in _LOCATIVE_TOKENS:
            return True
    return False

_SOURCE_SUFFIX_RE = re.compile(r"\s+(?:[-–—|·•]\s+)[^\-–—|·•]{2,42}$")


def sanitize_evidence_text(text: str | None, source_name: str | None = None, source_url: str | None = None) -> str:
    """Remove publisher attribution, domains and URLs so they cannot masquerade as places."""
    text = clean_text(text or "")
    if not text:
        return ""
    publisher_tokens: set[str] = set()
    if source_name:
        publisher_tokens.update(normalize_match(source_name).split())
    if source_url:
        dom = domain_of(source_url)
        if dom:
            root = dom.split(".")[0]
            publisher_tokens.update(normalize_match(root).split())
            text = re.sub(re.escape(dom), " ", text, flags=re.IGNORECASE)
    # Strip a trailing publisher suffix (" - France 24", " | Hespress") only when it
    # actually matches the publisher name/domain — never strip arbitrary title tails
    # such as " - 10 dead" or " - Casablanca".
    suffix_match = _SOURCE_SUFFIX_RE.search(text)
    if suffix_match:
        suffix_tokens = set(normalize_match(suffix_match.group(0)).split())
        if suffix_tokens and publisher_tokens and (suffix_tokens & publisher_tokens):
            text = text[: suffix_match.start()].rstrip()
    if source_name:
        for variant in {source_name, re.sub(r"\(.*?\)", "", source_name).strip()}:
            if variant and len(variant) >= 4:
                text = re.sub(re.escape(variant), " ", text, flags=re.IGNORECASE)
    text = re.sub(r"https?://\S+|www\.\S+|\S+@\S+", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def _find_context(raw_text: str, aliases: list[str], fallback: str) -> str:
    if not raw_text:
        return truncate(fallback, 160)
    for alias in aliases:
        if not alias:
            continue
        m = re.search(re.escape(alias), raw_text, flags=re.IGNORECASE)
        if m:
            start = max(0, m.start() - 64)
            end = min(len(raw_text), m.end() + 88)
            snippet = raw_text[start:end].strip()
            prefix = "…" if start > 0 else ""
            suffix = "…" if end < len(raw_text) else ""
            return truncate(f"{prefix}{snippet}{suffix}", 170)
    return truncate(raw_text, 160)


def _query_context(parsed: dict[str, Any] | None) -> dict[str, Any]:
    parsed = parsed or {}
    return {
        "query_country": parsed.get("country"),
        "query_city": parsed.get("city"),
        "query_city_location": parsed.get("city_location"),
        "query_region": parsed.get("region"),
    }


def _country_score(entry: dict[str, Any]) -> float:
    score = entry["hits"] * 1.0 + len(entry["aliases"]) * 0.35
    if entry["in_title"]:
        score += 1.6
    longest = max((len(a.split()) for a in entry["aliases"]), default=1)
    score += longest * 0.25
    return score


def extract_location(
    title: str | None,
    body: str | None,
    *,
    parsed: dict[str, Any] | None = None,
    provider_hint: dict[str, Any] | None = None,
    source_name: str | None = None,
    source_url: str | None = None,
) -> dict[str, Any]:
    """Deterministic, synchronous location extraction from title + excerpt text."""
    gz = get_gazetteer()
    q = _query_context(parsed)
    q_country = q["query_country"]
    q_city_loc = q["query_city_location"]
    q_region = get_region(q["query_region"]) if q["query_region"] else None
    q_region_codes = set(q_region["country_codes"]) if q_region else set()

    clean_title = sanitize_evidence_text(title, source_name, source_url)
    clean_body = sanitize_evidence_text(body, source_name, source_url)
    raw_combined = f"{clean_title}. {clean_body}".strip()
    diag: dict[str, Any] = {"city_candidates": [], "country_mentions": [], "region_candidates": [], "reason": None}

    # 1) Explicit country mentions in the evidence.
    country_hits = gz.match_country_mentions(clean_title, clean_body)
    ranked_countries = sorted(country_hits.values(), key=lambda e: -_country_score(e))
    for e in ranked_countries:
        e["_score"] = _country_score(e)
    top_country = ranked_countries[0]["code"] if ranked_countries else None
    explicit_codes = [e["code"] for e in ranked_countries]
    diag["country_mentions"] = [{"code": e["code"], "hits": e["hits"], "in_title": e["in_title"], "score": round(e["_score"], 2)} for e in ranked_countries[:5]]

    # 2) City mentions with disambiguation.
    city_hits = gz.match_city_mentions(clean_title, clean_body)
    scored_cities: list[tuple[float, Any, Any]] = []
    for idx, hit in city_hits.items():
        city = gz.cities[idx]
        if gz.city_is_soft_blocked(city, hit.alias, raw_combined, q_country, top_country):
            continue
        is_primary_alias = hit.alias in city.primary_aliases
        if not is_primary_alias and len(hit.alias.split()) == 1:
            # Single-token *alternate* names are collision-prone (e.g. GeoNames lists
            # "Veto" for Wete and "Yakubu" for Bauchi). Require evidence that the word
            # is actually being used as a place: a locative phrase or matching country.
            anchored_alt = (
                (top_country == city.country_code)
                or (q_country == city.country_code)
                or bool(q_city_loc and q_city_loc.get("id") == city.location_id)
                or _has_locative_before(raw_combined, hit.alias)
            )
            if not anchored_alt:
                continue
        score = hit.hits * (1.0 + (0.45 if hit.in_title else 0.0)) + len(hit.alias.split()) * 0.15
        if not is_primary_alias:
            score -= 0.25
        score += min(1.05, ((city.population or 0) / 1_000_000) ** 0.32 * 1.05) if city.population else 0.0
        score += (city.capital_rank or 0.0) * 0.45
        if top_country and city.country_code == top_country:
            score += 1.45
        elif top_country and city.country_code != top_country:
            score -= 0.15
        if q_country and city.country_code == q_country:
            score += 0.55
        if q_city_loc and city.location_id == q_city_loc.get("id"):
            score += 1.3
        if q_region_codes and city.country_code in q_region_codes:
            score += 0.18
        # Title mentions of lower-population localities can still be the true dateline.
        if hit.in_title and city.population and city.population < 500_000:
            score += 0.2
        scored_cities.append((score, idx, hit))
    scored_cities.sort(key=lambda x: -x[0])
    diag["city_candidates"] = [
        {"city": gz.cities[idx].name, "country": gz.cities[idx].country_code, "score": round(s, 2), "alias": hit.alias, "in_title": hit.in_title}
        for s, idx, hit in scored_cities[:6]
    ]

    city_location: dict[str, Any] | None = None
    location_basis: str | None = None
    if scored_cities:
        top_score, top_idx, top_hit = scored_cities[0]
        top_city = gz.cities[top_idx]
        top_alias_tokens = top_hit.alias.split()

        def _nested(alias: str) -> bool:
            """True when a shorter candidate alias is just part of the same phrase."""
            toks = alias.split()
            if not toks or len(toks) >= len(top_alias_tokens):
                return False
            n = len(toks)
            return any(top_alias_tokens[i:i + n] == toks for i in range(len(top_alias_tokens) - n + 1))

        competing = [c for c in scored_cities[1:] if not _nested(c[2].alias)]
        second = competing[0] if competing else None
        ambiguous = False
        if second:
            second_city = gz.cities[second[1]]
            gap = top_score - second[0]
            anchors_top = (top_country == top_city.country_code) or (q_country == top_city.country_code) or bool(q_city_loc and q_city_loc.get("id") == top_city.location_id)
            if second_city.country_code != top_city.country_code and gap < 0.32 and top_hit.alias != second[2].alias:
                # Genuinely mixed homonym mentions without a tie-breaker.
                if not anchors_top:
                    ambiguous = True
            elif second_city.location_id != top_city.location_id and gap < 0.30 and top_hit.alias != second[2].alias:
                # Several distinct cities are mentioned with similar weight (same or
                # different countries): only a matching city query can break the tie.
                city_query_anchor = bool(q_city_loc and q_city_loc.get("id") == top_city.location_id)
                headline_decides = top_hit.in_title and not second[2].in_title and gap >= 0.18
                if not city_query_anchor and not headline_decides:
                    ambiguous = True
        if not ambiguous:
            matched_primary = top_hit.alias in top_city.primary_aliases
            confidence = 0.5
            if top_hit.in_title:
                confidence += 0.11
            if top_country and top_city.country_code == top_country:
                confidence += 0.10
            if (q_country and top_city.country_code == q_country) or (q_city_loc and q_city_loc.get("id") == top_city.location_id):
                confidence += 0.07
            if second is None or (top_score - second[0]) > 0.8:
                confidence += 0.07
            if top_city.capital_rank >= 0.7:
                confidence += 0.04
            if not matched_primary:
                confidence -= 0.03
            if top_hit.alias in SOFT_BLOCKED_PLACE_ALIASES:
                confidence -= 0.12
            confidence = max(0.38, min(0.95, confidence))
            evidence = {
                "matched_text": top_hit.alias,
                "field": "title" if top_hit.in_title else "body",
                "context": _find_context(clean_title if top_hit.in_title else (clean_body or clean_title), [top_city.name, top_city.ascii_name, top_hit.alias], raw_combined),
                "rule": "gazetteer_city_mention",
                "mention_count": top_hit.hits,
                "explicit_country_context": top_country,
            }
            city_location = city_to_location(top_city, evidence=evidence, confidence=confidence, source="gazetteer:geonames")
            context_bits = []
            if top_country == top_city.country_code:
                context_bits.append(f"corroborated by the country mention ({top_country})")
            if q_country == top_city.country_code:
                context_bits.append("consistent with the query's target country")
            if second is not None and gz.cities[second[1]].country_code != top_city.country_code:
                context_bits.append("preferred over homonym candidates by population/context")
            basis = (
                f"City resolved to {top_city.name}, {top_city.country_code} (GeoNames {top_city.geoname_id}) "
                f"from a mention in the {'headline' if top_hit.in_title else 'article excerpt'}"
                + (f"; {', '.join(context_bits)}" if context_bits else "")
                + "."
            )
            diag["reason"] = "city_mention"
            return {
                "location": city_location,
                "location_basis": basis,
                "diagnostics": diag,
            }
        diag["reason"] = "ambiguous_city_mentions"

    # 3) Administrative region mention (only when no city could be resolved).
    region_hits = gz.match_region_mentions(clean_title, clean_body)
    scored_regions: list[tuple[float, dict[str, Any]]] = []
    for _idx, entry in region_hits.items():
        a1 = entry["admin1"]
        name_norm = normalize_match(a1.name)
        if len(name_norm) < 6 and " " not in name_norm:
            # Very short generic region names ("Nord", "Centre") need country anchoring.
            if not ((top_country and a1.country_code == top_country) or (q_country and a1.country_code == q_country)):
                continue
        score = entry["hits"] * 1.0 + (0.6 if entry["in_title"] else 0.0)
        if top_country and a1.country_code == top_country:
            score += 1.2
        if q_country and a1.country_code == q_country:
            score += 0.5
        if q_region and a1.country_code not in q_region_codes:
            score -= 0.4
        scored_regions.append((score, entry))
    scored_regions.sort(key=lambda x: -x[0])
    diag["region_candidates"] = [
        {"region": e["admin1"].name, "country": e["admin1"].country_code, "score": round(s, 2)} for s, e in scored_regions[:4]
    ]
    if scored_regions:
        r_score, entry = scored_regions[0]
        a1 = entry["admin1"]
        anchored = (top_country == a1.country_code) or (q_country == a1.country_code) or (bool(q_region_codes) and a1.country_code in q_region_codes) or len(normalize_match(a1.name).split()) >= 2
        if anchored and r_score >= 1.0:
            conf = 0.55 + (0.08 if entry["in_title"] else 0.0) + (0.07 if top_country == a1.country_code else 0.0)
            conf = max(0.4, min(0.78, conf))
            evidence = {
                "matched_text": sorted(entry["aliases"])[0] if entry["aliases"] else a1.name,
                "field": "title" if entry["in_title"] else "body",
                "context": _find_context(clean_title if entry["in_title"] else (clean_body or clean_title), [a1.name, a1.ascii_name], raw_combined),
                "rule": "gazetteer_admin1_mention",
                "explicit_country_context": top_country,
            }
            loc = admin1_to_location(a1, confidence=conf, evidence=evidence)
            if loc:
                basis = (
                    f"Administrative region resolved to {a1.name}, {a1.country_code} from a mention in the "
                    f"{'headline' if entry['in_title'] else 'article excerpt'}; the marker uses the region's "
                    f"administrative reference point ({a1.center_source or 'gazetteer:PPLA/PPLA2'})."
                )
                diag["reason"] = "region_mention"
                return {"location": loc, "location_basis": basis, "diagnostics": diag}

    # 4) Explicit country mention → country-level marker (centroid, never capital-by-default).
    if top_country:
        entry = ranked_countries[0]
        multi = len(ranked_countries) > 1
        conf = 0.55 + (0.08 if entry["in_title"] else 0.0) - (0.06 if multi else 0.0)
        alias = sorted(entry["aliases"])[0] if entry["aliases"] else top_country
        evidence = {
            "matched_text": alias,
            "field": "title" if entry["in_title"] else "body",
            "context": _find_context(clean_title if entry["in_title"] else (clean_body or clean_title), list(entry["aliases"]), raw_combined),
            "rule": "explicit_country_mention",
            "other_countries_mentioned": [c for c in explicit_codes if c != top_country][:4],
        }
        loc = country_marker_location(top_country, confidence=max(0.4, min(0.72, conf)), evidence=evidence)
        if loc:
            c = get_country(top_country)
            basis = (
                f"Only the country ({c['name'] if c else top_country}) is established from an explicit mention; "
                "the marker sits at the Natural Earth country label point (centroid) — not an exact event coordinate and not automatically the capital."
            )
            diag["reason"] = "country_mention"
            return {"location": loc, "location_basis": basis, "diagnostics": diag}

    # 5) Provider query-match hint (GDELT matched the exact country/city query in the article body).
    if provider_hint:
        hint_cc = provider_hint.get("country")
        if provider_hint.get("city_location") and hint_cc:
            base = dict(provider_hint["city_location"])
            base["confidence"] = round(float(provider_hint.get("confidence", 0.55)), 2)
            base["source"] = "provider_query_match:gdelt"
            base["evidence"] = {
                "matched_text": base.get("name"),
                "field": "provider_query_match",
                "rule": "gdelt_city_query_match",
                "context": "GDELT returned this article for an exact city-name query, so the city term appears in the article body; the title/excerpt did not name a finer place.",
            }
            basis = (
                f"Search provider matched the exact city query “{base.get('name')}” in the article body; no city name was found in the retrieved headline/excerpt, so the city is assigned at reduced confidence."
            )
            diag["reason"] = "provider_city_hint"
            return {"location": base, "location_basis": basis, "diagnostics": diag}
        if hint_cc:
            loc = country_marker_location(
                hint_cc, confidence=float(provider_hint.get("confidence", 0.42)), source="provider_query_match:gdelt",
                evidence={
                    "matched_text": get_country(hint_cc)["name"] if get_country(hint_cc) else hint_cc,
                    "field": "provider_query_match",
                    "rule": "gdelt_country_query_match",
                    "context": "GDELT returned this article for a country-name query, so the country term appears in the article body; no finer place was found in the retrieved text.",
                },
            )
            if loc:
                basis = (
                    "Country inferred from a provider query match: the article was returned for a query containing country-name terms, "
                    "so those terms appear in the full article text, but the headline/excerpt did not name a city or region. Marker is the country centroid."
                )
                diag["reason"] = "provider_country_hint"
                return {"location": loc, "location_basis": basis, "diagnostics": diag}

    diag["reason"] = diag["reason"] or "no_location_evidence"
    return {"location": None, "location_basis": None, "diagnostics": diag}


# ── LLM-assisted location validation & geocoding ─────────────────────────────
def validate_llm_location(mention: dict[str, Any] | None, title: str | None, body: str | None) -> bool:
    """Require the model's place name to actually occur in the article text."""
    if not mention or not isinstance(mention, dict):
        return False
    name = clean_text(str(mention.get("name") or ""), max_len=120)
    if len(name) < 3:
        return False
    norm_name = normalize_match(name)
    norm_text = " " + normalize_match(f"{title or ''} {body or ''}") + " "
    tokens = norm_name.split()
    if not tokens:
        return False
    if f" {norm_name} " in norm_text:
        return True
    # Allow a distinctive head token (e.g. "Mohammed V Airport" -> "airport" is not
    # distinctive, so require the rarest token to appear when the full phrase does not).
    generic = {"airport", "stadium", "university", "hospital", "hotel", "port", "station", "square", "bridge",
               "ministry", "parliament", "palace", "mosque", "church", "market", "court", "museum", "school",
               "street", "road", "avenue", "city", "centre", "center", "north", "south", "east", "west",
               "aéroport", "stade", "université", "hôpital", "hôtel", "gare", "place", "pont", "ministère",
               "palais", "mosquée", "église", "marché", "tribunal", "musée", "école", "rue", "avenue"}
    distinctive = [t for t in tokens if t not in generic and len(t) >= 4]
    if not distinctive:
        return False
    return all(f" {t} " in norm_text for t in distinctive[:2])


async def geocode_llm_location(
    mention: dict[str, Any],
    *,
    title: str | None,
    body: str | None,
    parsed: dict[str, Any] | None,
    geocoder: Geocoder,
    client: Any,
    cache: Any,
    deterministic_city: str | None = None,
    top_explicit_country: str | None = None,
) -> dict[str, Any] | None:
    """Validate a model-suggested place against the text, then resolve coordinates via the geocoder."""
    if not validate_llm_location(mention, title, body):
        return None
    parsed = parsed or {}
    name = clean_text(str(mention.get("name")), max_len=120)
    cc = (mention.get("country_code") or None)
    cc = cc.upper() if isinstance(cc, str) and len(cc) == 2 else None
    target_cc = cc or (mention.get("country") if len(str(mention.get("country") or "")) == 2 else None)
    target_cc = target_cc.upper() if target_cc else None
    if not target_cc:
        target_cc = top_explicit_country or parsed.get("country")
    if parsed.get("country") and target_cc and target_cc != parsed["country"]:
        # Do not accept a location outside the requested country for a country/city query.
        return None
    precision_hint = str(mention.get("precision") or mention.get("precision_hint") or "").lower().strip()
    if precision_hint not in _PRECISION_RANK:
        lowered = name.lower()
        if any(w in lowered for w in ("airport", "stadium", "university", "hospital", "hotel", "port", "station", "square", "bridge", "ministry", "parliament", "palace", "mosque", "church", "museum", "school", "aéroport", "stade", "université", "hôpital", "hôtel", "gare", "place", "pont", "ministère", "palais", "mosquée", "musée", "école")):
            precision_hint = "venue"
        else:
            precision_hint = "city"
    city_hint = mention.get("city") or mention.get("locality") or deterministic_city or parsed.get("city")
    loc = await geocoder.geocode_name(
        name, country_code=target_cc, city_hint=city_hint if isinstance(city_hint, str) else None,
        precision_hint=precision_hint if precision_hint in ("venue", "district") else None, client=client, cache=cache,
    )
    if not loc:
        return None
    if target_cc and loc.get("country_code") and loc["country_code"] != target_cc:
        return None
    if parsed.get("country") and loc.get("country_code") and loc["country_code"] != parsed["country"]:
        return None
    confidence_by_precision = {"venue": 0.74, "district": 0.72, "city": 0.70, "region": 0.60, "country": 0.50}
    loc = dict(loc)
    loc["confidence"] = confidence_by_precision.get(loc.get("precision", "city"), 0.62)
    loc["evidence"] = {
        "matched_text": name,
        "field": "assistant_extraction",
        "context": truncate(clean_text(f"{title or ''} {body or ''}"), 150),
        "rule": "llm_extracted_mention_validated_in_text_then_geocoded",
        "original_mention": {k: mention.get(k) for k in ("name", "admin1", "city", "precision") if mention.get(k)},
    }
    return loc


# ── Venue phrase candidates (for explicit named facilities in text) ──────────
_VENUE_WORDS_EN = r"Airport|Stadium|University|Hospital|Hotel|Port|Station|Square|Bridge|Ministry|Parliament|Palace|Mosque|Church|Market|Prison|Court|Museum|School|Factory|Refinery|Base|Avenue|Street|Road|Boulevard"
_VENUE_WORDS_FR = r"Aéroport|Stade|Université|Hôpital|Hôtel|Gare|Place|Pont|Ministère|Parlement|Palais|Mosquée|Église|Marché|Prison|Tribunal|Musée|École|Usine|Raffinerie|Avenue|Rue|Boulevard"
_VENUE_AFTER_RE = re.compile(rf"\b((?:[A-ZÀ-Ý][\w'’.-]+\s+){{0,4}}(?:{_VENUE_WORDS_EN}|{_VENUE_WORDS_FR}))\b")
_VENUE_BEFORE_RE = re.compile(rf"\b((?:{_VENUE_WORDS_EN}|{_VENUE_WORDS_FR})\s+(?:(?:de|du|des|d'|la|le|les)\s+)?(?:[A-ZÀ-Ý][\w'’-]+\s*){{1,4}})\b")
_VENUE_STOP = {"the", "a", "an", "this", "that", "new", "local", "main", "central", "national", "international", "le", "la", "les", "un", "une", "ce", "cette", "nouveau", "nouvelle", "grand", "grande"}


def extract_venue_phrases(title: str | None, body: str | None) -> list[str]:
    """Find explicitly named facilities ("Mohammed V Airport", "Stade de France")."""
    text = clean_text(f"{title or ''}. {body or ''}")
    out: list[str] = []
    for regex in (_VENUE_AFTER_RE, _VENUE_BEFORE_RE):
        for m in regex.finditer(text):
            phrase = m.group(1).strip(" .,;:'\"")
            words = phrase.split()
            if len(words) < 2 or len(words) > 6:
                continue
            if words[0].lower() in _VENUE_STOP:
                continue
            # Keep only phrases where at least one non-keyword proper-noun token exists.
            kw = set(_VENUE_WORDS_EN.split("|")) | set(_VENUE_WORDS_FR.split("|"))
            proper = [w for w in words if w not in kw and w[:1].isupper()]
            if not proper:
                continue
            if phrase not in out:
                out.append(phrase)
    return out[:4]


def better_location(candidate: dict[str, Any] | None, current: dict[str, Any] | None) -> bool:
    if not candidate:
        return False
    if not current:
        return True
    return _PRECISION_RANK.get(candidate.get("precision", ""), 0) > _PRECISION_RANK.get(current.get("precision", ""), 0)
