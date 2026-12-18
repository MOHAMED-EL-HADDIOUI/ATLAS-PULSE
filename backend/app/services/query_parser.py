"""Natural-language news query parser (English, French, Arabic + extensible).

Turns free text such as "Give me the top news today in Morocco" into structured
retrieval parameters: country / city / region, date window in the target
timezone, categories, sort, language, limit and topic keywords.
"""
from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone
from typing import Any
from zoneinfo import ZoneInfo

from ..registry.catalog import (
    categories as category_defs,
    get_country,
    get_region,
    normalized_region_aliases,
)
from ..registry.gazetteer import city_to_location, get_gazetteer
from ..text import detect_language, keyword_pattern, normalize_match
from .classifier import classify_text

COMMAND_WORDS = {
    # English
    "give", "show", "find", "tell", "me", "get", "see", "display", "list", "fetch", "want", "need", "please", "can",
    "you", "what", "whats", "what's", "happening", "happened", "going", "on", "news", "story", "stories", "top",
    "latest", "breaking", "major", "events", "event", "headlines", "around", "world", "today", "now", "right", "about",
    "in", "from", "of", "for", "the", "a", "an", "and", "or", "is", "are", "there", "any", "new", "recent", "update",
    "updates", "live", "current", "currently", "happening", "all", "some", "my", "our", "this", "these", "past", "last",
    "hours", "hour", "days", "day", "weeks", "week", "month", "months", "today's", "tonight", "morning", "evening",
    # French
    "donne", "donnez", "moi", "montre", "montrez", "trouve", "trouvez", "dis", "dites", "voir", "affiche", "affichez",
    "actualite", "actualites", "infos", "info", "nouvelles", "dernieres", "derniere", "derniers", "dernier", "plus",
    "récentes", "recentes", "récent", "recent", "grands", "grandes", "grand", "grande", "principaux", "principales",
    "evenements", "événements", "evenement", "événement", "qui", "se", "passe", "passent", "il", "y", "a", "dans", "en",
    "au", "aux", "du", "de", "des", "le", "la", "les", "un", "une", "sur", "pour", "avec", "et", "ou", "ce", "cette",
    "ces", "aujourd", "hui", "maintenant", "actuellement", "monde", "entier", "autour", "sujet", "sur", "quest",
    "quoi", "comment", "pourquoi", "quoi", "tous", "toutes", "tout", "toute",
    # Arabic
    "أعطني", "اعطني", "هات", "أرني", "ارني", "أظهر", "اظهر", "اعرض", "ماذا", "ما", "يحدث", "حدث", "يجري", "الجارية",
    "أخبار", "اخبار", "خبر", "أنباء", "انباء", "أهم", "اهم", "أبرز", "ابرز", "أحدث", "احدث", "آخر", "اخر", "عاجل",
    "عاجلة", "اليوم", "الآن", "الان", "حاليا", "حالياً", "الليلة", "الصباح", "المساء", "في", "من", "عن", "على", "إلى",
    "الى", "حول", "بشأن", "بخصوص", "هذا", "هذه", "ذلك", "التي", "الذي", "كل", "جميع", "بعض", "هل", "هناك", "حدث",
    "الأحداث", "الاحداث", "أحداث", "احداث", "أخبار", "أخبار", "أخبار", "الأخيرة", "الاخيرة", "الجديدة", "جديد",
    "أخرى", "اخرى", "أي", "اي", "لي", "من فضلك", "المرجو", "منطقة", "دولة", "بلد", "مدينة", "العالم",
    # date & time words (so they never leak into topic keywords)
    "today", "tonight", "morning", "evening", "yesterday", "week", "weekly", "month", "monthly", "hour", "hours",
    "day", "days", "weeks", "months", "past", "last", "this", "around", "right", "now", "currently", "breaking",
    "aujourd", "hui", "hier", "soir", "matin", "semaine", "hebdomadaire", "mois", "mensuel", "heure", "heures",
    "jour", "jours", "derniers", "dernieres", "dernière", "derniere", "dernier", "récentes", "recentes", "récent",
    "recent", "maintenant", "actuellement", "direct", "urgent", "urgence", "cette", "ce", "cet",
    "اليوم", "الليلة", "الصباح", "المساء", "أمس", "امس", "البارحة", "الأسبوع", "الاسبوع", "أسبوع", "اسبوع",
    "الشهر", "شهر", "ساعة", "ساعات", "يوم", "أيام", "ايام", "الآن", "الان", "حالياً", "حاليا", "عاجل", "عاجلة",
    "الماضي", "الماضية", "هذا", "هذه", "آخر", "خلال", "المقبلة", "القادمة",
}

NOW_PATTERNS = [
    r"\bright now\b", r"\bbreaking\b", r"\bjust in\b", r"\bcurrently\b", r"\bat the moment\b", r"\blive\b",
    r"\bbreaking news\b", r"\burgent\b", r"\blast minute\b",
    r"\bmaintenant\b", r"\ben ce moment\b", r"\bimmédiat", r"\bimmediat", r"\bdernière minute\b", r"\bderniere minute\b",
    r"\ben direct\b", r"\burgence\b", r"\burgent\b",
    r"الآن", r"الان", r"عاجل", r"عاجلة", r"اللحظة", r"حالياً", r"حاليا", r"مباشر", r"آخر لحظة",
]
TODAY_PATTERNS = [r"\btoday\b", r"\btonight\b", r"\bthis morning\b", r"\bthis evening\b", r"\btoday's\b", r"\baujourd'?hui\b", r"\baujourd\s+hui\b", r"\bce soir\b", r"\bce matin\b", r"اليوم", r"هذا المساء", r"هذه الليلة", r"الليلة", r"صباح اليوم", r"مساء اليوم"]
YESTERDAY_PATTERNS = [r"\byesterday\b", r"\byesterday's\b", r"\bhier\b", r"أمس", r"امس", r"البارحة", r"يوم أمس", r"يوم امس"]
LAST_7_PATTERNS = [r"\bthis week\b", r"\blast week\b", r"\bpast week\b", r"\blast 7 days\b", r"\b7 days\b", r"\bweekly\b", r"\bpast 7 days\b", r"\bcette semaine\b", r"\bsemaine dernière\b", r"\bsemaine derniere\b", r"\b7 derniers jours\b", r"\bsept derniers jours\b", r"هذا الأسبوع", r"هذا الاسبوع", r"الأسبوع الماضي", r"الاسبوع الماضي", r"آخر 7 أيام", r"آخر أسبوع", r"آخر اسبوع", r"اسبوع"]
LAST_30_PATTERNS = [r"\bthis month\b", r"\blast month\b", r"\bpast month\b", r"\blast 30 days\b", r"\b30 days\b", r"\bmonthly\b", r"\bce mois\b", r"\bmois dernier\b", r"\b30 derniers jours\b", r"هذا الشهر", r"الشهر الماضي", r"آخر 30 يوما", r"آخر 30 يوم", r"آخر شهر"]
RECENCY_PATTERNS = [r"\blatest\b", r"\bnewest\b", r"\bmost recent\b", r"\brecent\b", r"\bjust in\b", r"\bbreaking\b", r"\bright now\b", r"\blive\b", r"\bdernières\b", r"\bdernieres\b", r"\bdernière\b", r"\bderniere\b", r"\bderniers\b", r"\bdernier\b", r"\brécentes\b", r"\brecentes\b", r"\brécent\b", r"\brecent\b", r"\bà l'instant\b", r"\bmaintenant\b", r"\ben direct\b", r"\bعاجل\b", r"\bعاجلة\b", r"الآن", r"الان", r"آخر", r"أحدث", r"احدث", r"الأخيرة", r"الاخيرة", r"اللحظة"]
IMPORTANCE_PATTERNS = [r"\btop\b", r"\bmajor\b", r"\bmost important\b", r"\bimportant\b", r"\bbiggest\b", r"\bkey\b", r"\bmain\b", r"\bprincipaux\b", r"\bprincipales\b", r"\bplus importants\b", r"\bgrands\b", r"\bgrandes\b", r"\bmajeurs\b", r"\bmajeures\b", r"أهم", r"اهم", r"أبرز", r"ابرز", r"أكبر", r"اكبر", r"الرئيسية", r"رئيسية"]

_ROLLING_RE = re.compile(
    r"(?:last|past|derni[eè]res?|derniers?|ces derniers?|خلال|آخر)\s+(\d{1,3})\s*(hours?|hrs?|heures?|days?|jours?|weeks?|semaines?|ساعات|ساعة|أيام|ايام|يوم|أسابيع|اسابيع|أسبوع|اسبوع)",
    re.IGNORECASE,
)
_LIMIT_RE = re.compile(r"\b(?:top|limit|first|show|give|me|give me|max|maximum)\s+(\d{1,3})\b|\b(\d{1,3})\s+(?:stories|articles|headlines|news|items|résultats|resultats|articles|actualités|actualites|أخبار|قصص|مقالات)\b", re.IGNORECASE)


def _any(patterns: list[str], text: str) -> bool:
    return any(re.search(p, text) for p in patterns)


def _tz(name: str | None) -> ZoneInfo:
    try:
        return ZoneInfo(name or "UTC")
    except Exception:
        return ZoneInfo("UTC")


def compute_date_window(date_range: str, now_utc: datetime, tz: ZoneInfo, custom_hours: int | None = None) -> tuple[datetime, datetime]:
    now_utc = now_utc.astimezone(timezone.utc)
    local_now = now_utc.astimezone(tz)
    if date_range == "now":
        return now_utc - timedelta(hours=24), now_utc
    if date_range == "today":
        start_local = local_now.replace(hour=0, minute=0, second=0, microsecond=0)
        start_utc = start_local.astimezone(timezone.utc)
        # At the very beginning of a local day "today" would otherwise cover only
        # minutes; extend to the last 24h when the local day is under 3h old.
        if (now_utc - start_utc) < timedelta(hours=3):
            return now_utc - timedelta(hours=24), now_utc
        return start_utc, now_utc
    if date_range == "yesterday":
        start_local = (local_now - timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
        end_local = local_now.replace(hour=0, minute=0, second=0, microsecond=0)
        return start_local.astimezone(timezone.utc), end_local.astimezone(timezone.utc)
    if date_range == "last_7_days":
        return now_utc - timedelta(days=7), now_utc
    if date_range == "last_30_days":
        return now_utc - timedelta(days=30), now_utc
    if date_range == "custom" and custom_hours:
        return now_utc - timedelta(hours=custom_hours), now_utc
    return now_utc - timedelta(days=7), now_utc


def _match_region(norm_query: str) -> tuple[str | None, int]:
    best: tuple[str | None, int] = (None, 0)
    for alias, key in normalized_region_aliases():
        if not alias:
            continue
        if keyword_pattern(alias).search(norm_query):
            score = len(alias.split()) * 10 + len(alias)
            if score > best[1]:
                best = (key, score)
    return best[0], best[1]


def _match_country(norm_query: str, original_query: str) -> tuple[str | None, str | None]:
    from ..registry.catalog import load_countries

    gz = get_gazetteer()
    hits = gz.match_country_mentions(norm_query, "")
    # Explicit ISO alpha-2 / alpha-3 codes written in upper case ("US", "UAE", "MAR").
    codes: list[tuple[str, str]] = []
    a3_map = {c["cca3"].upper(): c["code"] for c in load_countries() if c.get("cca3")}
    for token in re.findall(r"\b[A-Za-z]{2,3}\b", original_query):
        if not token.isupper():
            continue
        upper = token.upper()
        c = get_country(upper)
        if c:
            codes.append((c["code"], token))
        elif upper in a3_map:
            codes.append((a3_map[upper], token))

    best_code: str | None = None
    best_alias: str | None = None
    best_score = 0.0
    for code, entry in hits.items():
        longest = max((a for a in entry["aliases"]), key=lambda a: (len(a.split()), len(a)), default="")
        score = len(longest.split()) * 10 + len(longest) + entry["hits"] * 1.5 + (4 if entry["in_title"] else 0)
        if score > best_score:
            best_score, best_code, best_alias = score, code, longest
    for code, token in codes:
        score = 30.0 + len(token)
        if score > best_score:
            best_score, best_code, best_alias = score, code, token
    return best_code, best_alias


def _match_city(norm_query: str, original_query: str, explicit_country: str | None) -> dict[str, Any] | None:
    gz = get_gazetteer()
    hits = gz.match_city_mentions(norm_query, "")
    if not hits:
        return None
    scored: list[tuple[float, int, Any]] = []
    for idx, hit in hits.items():
        city = gz.cities[idx]
        already_capital = original_query and city.ascii_name and city.ascii_name.lower() in original_query.lower()
        # Use the raw query for soft-block capitalisation heuristics.
        if gz.city_is_soft_blocked(city, hit.alias, original_query, explicit_country, explicit_country):
            continue
        score = 0.0
        score += len(hit.alias.split()) * 2.2 + min(len(hit.alias), 14) * 0.12
        score += min(hit.hits, 3) * 0.7
        score += min(1.6, (city.population / 1_000_000) ** 0.35 * 1.55) if city.population else 0.0
        score += city.capital_rank * 1.15
        if explicit_country and city.country_code == explicit_country:
            score += 3.2
        # Capitalised primary name in the query is a strong signal.
        if original_query and re.search(rf"(?<!\w){re.escape(city.name)}(?!\w)", original_query):
            score += 0.8
        scored.append((score, idx, hit))
    if not scored:
        return None
    scored.sort(key=lambda x: -x[0])
    top_score, top_idx, top_hit = scored[0]
    second_score = scored[1][0] if len(scored) > 1 else 0.0
    top_city = gz.cities[top_idx]
    # Reject very weak / ambiguous matches (e.g. a common-word collision).
    if top_score < 3.6:
        return None
    if second_score and top_score - second_score < 0.45 and gz.cities[scored[1][1]].country_code != top_city.country_code and not explicit_country:
        # Ambiguous homonym city with no country anchor: ask for confirmation via
        # country precision instead of silently mislocating.
        return None
    loc = city_to_location(top_city, evidence={"matched_text": top_hit.alias, "field": "query"}, confidence=0.9, source="gazetteer:query_parser")
    return loc


def parse_query(query: str, now: datetime | None = None) -> dict[str, Any]:
    original = (query or "").strip()
    norm = normalize_match(original)
    now_utc = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    out_lang = detect_language(original)

    # 1) Regions & countries & cities
    region_key, region_score = _match_region(norm)
    country_code, country_alias = _match_country(norm, original)
    city_loc = _match_city(norm, original, country_code)

    # If a city matched and no country was explicit, derive country from the city.
    if city_loc and not country_code:
        country_code = city_loc["country_code"]

    target_type = "global"
    region = None
    region_name = None
    city = None
    city_location = None
    if city_loc:
        target_type = "city"
        city = city_loc["name"]
        city_location = city_loc
        country_code = city_loc["country_code"] if not country_code else country_code
    elif country_code:
        target_type = "country"
    elif region_key and region_key != "global":
        target_type = "region"
        region = region_key
        rd = get_region(region_key)
        region_name = rd["name"] if rd else region_key

    country = get_country(country_code) if country_code else None

    # 2) Time window
    custom_hours: int | None = None
    rolling_match = _ROLLING_RE.search(original)
    is_breaking = _any(NOW_PATTERNS, norm)
    if rolling_match:
        date_range = "custom"
        amount = int(rolling_match.group(1))
        unit = rolling_match.group(2).lower()
        if unit.startswith(("h", "heure", "ساع")):
            custom_hours = amount
        elif unit.startswith(("w", "semaine", "أسبوع", "اسبوع", "أسابيع", "اسابيع")):
            custom_hours = amount * 24 * 7
        else:
            custom_hours = amount * 24
        custom_hours = max(6, min(custom_hours, 24 * 90))
        if custom_hours == 24 * 30:
            date_range, custom_hours = "last_30_days", None
        elif custom_hours == 24 * 7:
            date_range, custom_hours = "last_7_days", None
    elif _any(YESTERDAY_PATTERNS, norm):
        date_range = "yesterday"
    elif _any(TODAY_PATTERNS, norm):
        date_range = "today"
    elif is_breaking:
        date_range = "now"
    elif _any(LAST_30_PATTERNS, norm):
        date_range = "last_30_days"
    elif _any(LAST_7_PATTERNS, norm):
        date_range = "last_7_days"
    else:
        date_range = "last_7_days"

    # 3) Sort
    recency = is_breaking or _any(RECENCY_PATTERNS, norm)
    importance = _any(IMPORTANCE_PATTERNS, norm)
    if is_breaking or (recency and not importance):
        sort = "recency"
    else:
        sort = "importance"

    # 4) Categories
    classified = classify_text(original, "")
    cat_scores: dict[str, float] = dict(classified["scores"])
    # Explicit category keys / display names in the query ("conflict news", "society").
    for key, cdef in category_defs().items():
        if key == "general":
            continue
        forms = [key] + [cdef.get("name") or ""] + list((cdef.get("names") or {}).values())
        for form in forms:
            form_norm = normalize_match(form)
            if form_norm and keyword_pattern(form_norm).search(norm):
                cat_scores[key] = max(cat_scores.get(key, 0.0), 1.35)
                break
    cats = [k for k, v in sorted(cat_scores.items(), key=lambda kv: (-kv[1], kv[0])) if v >= 1.1 and k in category_defs()][:3]

    # 5) Limit
    limit = 20
    lm = _LIMIT_RE.search(original)
    if lm:
        try:
            n = int(lm.group(1) or lm.group(2))
            if 5 <= n <= 50:
                limit = n
        except (TypeError, ValueError):
            pass

    # 6) Timezone
    tz_name = "UTC"
    if city_location and city_location.get("timezone"):
        tz_name = city_location["timezone"]
    elif country and country.get("timezone"):
        tz_name = country["timezone"]
    elif region:
        tz_name = "UTC"
    tz = _tz(tz_name)
    start, end = compute_date_window(date_range, now_utc, tz, custom_hours)
    local_now = now_utc.astimezone(tz)

    # 7) Topic keywords: meaningful query tokens not consumed by place/command/date words.
    consumed: set[str] = set(COMMAND_WORDS)
    if country:
        for a in country.get("aliases") or []:
            consumed.update(normalize_match(a).split())
        consumed.update(normalize_match(country["name"]).split())
    if city:
        consumed.update(normalize_match(city).split())
    if city_location:
        matched = (city_location.get("evidence") or {}).get("matched_text")
        if matched:
            consumed.update(normalize_match(matched).split())
    if country_alias:
        consumed.update(normalize_match(country_alias).split())
    if region and region_name:
        consumed.update(normalize_match(region_name).split())
    # Do not consume category keywords: they help ranking ("election", "earthquake").
    raw_tokens = norm.split()
    keywords: list[str] = []
    for tok in raw_tokens:
        if len(tok) < 3 or tok in consumed or tok.isdigit():
            continue
        if tok not in keywords:
            keywords.append(tok)
    keywords = keywords[:8]

    is_global = target_type == "global"
    parsed: dict[str, Any] = {
        "query": original,
        "country": country["code"] if country else None,
        "country_name": country["name"] if country else None,
        "region": region,
        "region_name": region_name,
        "city": city,
        "city_location": city_location,
        "target_type": target_type,
        "date_range": date_range,
        "date_start": start.isoformat().replace("+00:00", "Z"),
        "date_end": end.isoformat().replace("+00:00", "Z"),
        "timezone": tz_name,
        "local_time": local_now.isoformat(),
        "categories": cats,
        "sort": sort,
        "language": "auto",
        "output_language": out_lang,
        "limit": limit,
        "keywords": keywords,
        "is_global": is_global,
        "is_breaking": bool(is_breaking),
        "custom_hours": custom_hours,
    }
    return parsed


def apply_date_window(parsed: dict[str, Any], date_range: str | None = None, now: datetime | None = None) -> dict[str, Any]:
    """Recompute the date window for an existing parsed query (used by filters)."""
    import copy

    p = copy.deepcopy(parsed)
    if date_range:
        p["date_range"] = date_range
        p["custom_hours"] = None
    now_utc = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    tz = _tz(p.get("timezone") or "UTC")
    start, end = compute_date_window(p.get("date_range", "last_7_days"), now_utc, tz, p.get("custom_hours"))
    p["date_start"] = start.isoformat().replace("+00:00", "Z")
    p["date_end"] = end.isoformat().replace("+00:00", "Z")
    p["local_time"] = now_utc.astimezone(tz).isoformat()
    return p


def build_structured_query(
    *,
    country: str | None = None,
    city_location: dict[str, Any] | None = None,
    region: str | None = None,
    categories: list[str] | None = None,
    date_range: str = "last_7_days",
    sort: str = "importance",
    limit: int = 30,
    keywords: list[str] | None = None,
    language: str = "en",
    query_label: str | None = None,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Build parsed-query parameters without natural-language parsing (for endpoints)."""
    now_utc = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    country_obj = get_country(country) if country else None
    country_code = country_obj["code"] if country_obj else None
    target_type = "global"
    region_name = None
    if city_location:
        target_type = "city"
        country_code = city_location.get("country_code") or country_code
        country_obj = get_country(country_code) or country_obj
    elif region and region != "global":
        target_type = "region"
        rd = get_region(region)
        region_name = rd["name"] if rd else region
    elif country_obj:
        target_type = "country"

    tz_name = (city_location or {}).get("timezone") or (country_obj or {}).get("timezone") or "UTC"
    tz = _tz(tz_name)
    start, end = compute_date_window(date_range, now_utc, tz)
    valid_cats = [c for c in (categories or []) if c in category_defs() and c != "general"][:4]
    name = country_obj["name"] if country_obj else (region_name or "the world")
    if city_location:
        label = f"Latest news in {city_location['name']}, {name}"
    elif target_type == "region":
        label = f"Top news in {region_name}"
    elif target_type == "country":
        label = f"Top news in {name}"
    else:
        label = "Top news around the world"
    return {
        "query": query_label or label,
        "country": country_code,
        "country_name": country_obj["name"] if country_obj else None,
        "region": region if target_type == "region" else None,
        "region_name": region_name,
        "city": city_location.get("name") if city_location else None,
        "city_location": city_location,
        "target_type": target_type,
        "date_range": date_range,
        "date_start": start.isoformat().replace("+00:00", "Z"),
        "date_end": end.isoformat().replace("+00:00", "Z"),
        "timezone": tz_name,
        "local_time": now_utc.astimezone(tz).isoformat(),
        "categories": valid_cats,
        "sort": sort if sort in ("importance", "recency") else "importance",
        "language": "auto",
        "output_language": language if language in ("en", "fr", "ar") else "en",
        "limit": max(5, min(int(limit), 50)),
        "keywords": keywords or [],
        "is_global": target_type == "global",
        "is_breaking": False,
        "custom_hours": None,
    }
