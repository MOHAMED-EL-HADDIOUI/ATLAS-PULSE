"""GDELT DOC 2.0 provider — international news discovery with polite rate limiting."""
from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import time
from datetime import datetime, timezone
from typing import Any
from urllib.parse import urlencode

import httpx

from ..registry.catalog import get_country, get_region
from ..registry.feeds import source_profile
from ..text import canonicalize_url, clean_text, domain_of, normalize_match, parse_iso_datetime, source_name_from_domain
from .base import NormalizedArticle, NewsProvider, ProviderContext, ProviderResult, elapsed_ms

logger = logging.getLogger(__name__)

GDELT_URL = "https://api.gdeltproject.org/api/v2/doc/doc"

LANGUAGE_MAP = {
    "english": "en", "french": "fr", "arabic": "ar", "spanish": "es", "german": "de", "portuguese": "pt",
    "italian": "it", "dutch": "nl", "russian": "ru", "chinese": "zh", "japanese": "ja", "korean": "ko",
    "turkish": "tr", "swedish": "sv", "norwegian": "no", "danish": "da", "finnish": "fi", "greek": "el",
    "polish": "pl", "ukrainian": "uk", "persian": "fa", "urdu": "ur", "hindi": "hi", "hebrew": "he",
    "vietnamese": "vi", "indonesian": "id", "malay": "ms", "thai": "th", "romanian": "ro", "hungarian": "hu",
    "czech": "cs", "slovak": "sk", "bulgarian": "bg", "croatian": "hr", "serbian": "sr", "catalan": "ca",
    "pashto": "ps", "somali": "so", "swahili": "sw", "amharic": "am", "azerbaijani": "az", "kazakh": "kk",
    "uzbek": "uz", "bengali": "bn", "tamil": "ta", "burmese": "my", "khmer": "km", "sinhala": "si",
}

CATEGORY_TERMS: dict[str, list[str]] = {
    "politics": ["politics", "election", "government", "parliament", "president", "minister", "policy", "politique", "élection", "gouvernement", "سياسة", "انتخابات", "حكومة", "برلمان"],
    "conflict": ["war", "ceasefire", "military", "army", "attack", "airstrike", "missile", "troops", "militants", "guerre", "cessez-le-feu", "armée", "frappe", "حرب", "الجيش", "هجوم", "غارة", "صاروخ", "هدنة"],
    "economy": ["economy", "inflation", "trade", "markets", "bank", "investment", "budget", "économie", "banque", "investissement", "اقتصاد", "تضخم", "استثمار", "تجارة", "ميزانية"],
    "society": ["protest", "rights", "women", "migration", "refugees", "strike", "manifestation", "droits", "femmes", "migrants", "grève", "احتجاج", "حقوق", "المرأة", "هجرة", "إضراب"],
    "health": ["health", "hospital", "virus", "disease", "outbreak", "vaccine", "epidemic", "santé", "hôpital", "maladie", "vaccin", "épidémie", "صحة", "مستشفى", "وباء", "لقاح", "مرض"],
    "climate": ["climate", "environment", "emissions", "drought", "flood", "wildfire", "pollution", "climat", "environnement", "sécheresse", "inondation", "pollution", "مناخ", "بيئة", "جفاف", "فيضانات", "تلوث"],
    "disaster": ["earthquake", "flood", "explosion", "fire", "crash", "rescue", "disaster", "séisme", "inondation", "incendie", "explosion", "catastrophe", "زلزال", "فيضان", "انفجار", "حريق", "كارثة"],
    "technology": ["technology", "artificial intelligence", "cyber", "hacking", "software", "startup", "digital", "technologie", "numérique", "piratage", "تكنولوجيا", "ذكاء اصطناعي", "اختراق", "رقمي"],
    "energy": ["energy", "oil", "gas", "electricity", "nuclear", "renewable", "solar", "opec", "énergie", "pétrole", "électricité", "nucléaire", "طاقة", "نفط", "غاز", "كهرباء", "نووي"],
    "crime": ["murder", "arrested", "police", "court", "trial", "corruption", "fraud", "smuggling", "meurtre", "arrestation", "tribunal", "corruption", "جريمة", "اعتقال", "محكمة", "فساد"],
    "education": ["school", "university", "students", "teachers", "education", "école", "université", "étudiants", "تعليم", "مدرسة", "جامعة", "طلاب"],
    "diplomacy": ["diplomacy", "summit", "talks", "treaty", "agreement", "foreign minister", "diplomatie", "sommet", "négociations", "accord", "دبلوماسية", "قمة", "محادثات", "اتفاق"],
    "sports": ["football", "match", "league", "olympic", "world cup", "afcon", "football", "ligue", "coupe du monde", "كرة القدم", "مباراة", "الدوري", "كأس العالم"],
    "culture": ["culture", "film", "music", "festival", "museum", "heritage", "culture", "cinéma", "musique", "festival", "ثقافة", "فيلم", "موسيقى", "مهرجان", "تراث"],
    "travel": ["tourism", "airline", "airport", "flight", "hotel", "visa", "tourisme", "aéroport", "vol", "hôtel", "سياحة", "مطار", "فندق", "طيران"],
    "science": ["science", "research", "space", "nasa", "satellite", "rocket", "science", "recherche", "espace", "satellite", "علم", "فضاء", "قمر صناعي", "صاروخ"],
}

REGION_TERMS: dict[str, list[str]] = {
    "africa": ["Africa", "African Union", "Afrique", "أفريقيا", "افريقيا"],
    "middle-east": ["Middle East", "MENA", "Moyen-Orient", "الشرق الأوسط"],
    "europe": ["Europe", "European Union", "EU", "Europe", "أوروبا", "الاتحاد الأوروبي"],
    "asia": ["Asia", "Asian", "Asie", "آسيا", "اسيا"],
    "north-america": ["North America", "United States", "Canada", "Mexico", "Amérique du Nord"],
    "south-america": ["South America", "Latin America", "Amérique du Sud", "Amérique latine", "أمريكا الجنوبية"],
    "oceania": ["Oceania", "Australia", "New Zealand", "Pacific", "Océanie", "أوقيانوسيا"],
    "maghreb": ["Maghreb", "North Africa", "Afrique du Nord", "المغرب العربي", "شمال أفريقيا"],
    "sahel": ["Sahel", "الساحل"],
    "horn-of-africa": ["Horn of Africa", "Corne de l'Afrique", "القرن الأفريقي"],
    "gulf": ["Gulf", "GCC", "الخليج"],
    "levant": ["Levant", "الشام", "بلاد الشام"],
    "sub-saharan-africa": ["Sub-Saharan Africa", "Afrique subsaharienne", "أفريقيا جنوب الصحراء"],
    "southeast-asia": ["Southeast Asia", "ASEAN", "Asie du Sud-Est", "جنوب شرق آسيا"],
    "central-asia": ["Central Asia", "Asie centrale", "آسيا الوسطى"],
    "balkans": ["Balkans", "Western Balkans", "البلقان"],
    "scandinavia": ["Scandinavia", "Nordic", "Scandinavie", "الدول الاسكندنافية"],
    "caribbean": ["Caribbean", "Caraïbes", "الكاريبي"],
}

GLOBAL_TERMS = [
    "breaking", "ceasefire", "election", "protest", "summit", "peace talks", "offensive", "resignation",
    "state of emergency", "evacuation", "hostage", "sanctions", "treaty", "crisis",
]

# Shared process-wide throttle: GDELT asks for at most one request every five seconds.
_gdelt_lock = asyncio.Lock()
_gdelt_last_request: float = 0.0
_gdelt_cooldown_until: float = 0.0


def _quote(term: str) -> str:
    term = term.strip()
    if not term:
        return ""
    if any(ch.isspace() for ch in term) or "-" in term:
        return '"' + term.replace('"', "") + '"'
    return term


def _group(terms: list[str]) -> str:
    quoted = [_quote(t) for t in terms if t and t.strip()]
    deduped = list(dict.fromkeys(quoted))
    if not deduped:
        return ""
    if len(deduped) == 1:
        return deduped[0]
    return "(" + " OR ".join(deduped) + ")"


def build_gdelt_query(parsed: dict[str, Any]) -> str:
    groups: list[str] = []
    target = parsed.get("target_type", "global")
    categories = parsed.get("categories") or []
    keywords = parsed.get("keywords") or []

    if target == "country" and parsed.get("country"):
        c = get_country(parsed["country"])
        if c:
            terms = [c["name"]]
            tr = c.get("translations") or {}
            for cand in (tr.get("fra"), tr.get("ara"), tr.get("eng")):
                if cand and cand not in terms and len(cand) <= 40:
                    terms.append(cand)
            # A few hand-curated colloquial aliases (e.g. "Etats-Unis", "UAE").
            for alias in c.get("aliases") or []:
                if alias not in terms and 3 <= len(alias) <= 26 and not alias.isupper():
                    terms.append(alias)
                if len(terms) >= 5:
                    break
            groups.append(_group(terms[:5]))
    elif target == "city" and parsed.get("city"):
        terms = [parsed["city"]]
        city_loc = parsed.get("city_location") or {}
        if city_loc.get("name") and city_loc["name"] not in terms:
            terms.append(city_loc["name"])
        groups.append(_group(terms))
    elif target == "region" and parsed.get("region"):
        terms = REGION_TERMS.get(parsed["region"], [])
        if parsed.get("region_name"):
            terms = [parsed["region_name"]] + list(terms)
        groups.append(_group(terms[:6]))

    if categories:
        groups.append(_group(CATEGORY_TERMS.get(categories[0], [])))
    elif keywords:
        groups.append(_group(keywords[:4]))
    elif not groups:
        groups.append(_group(GLOBAL_TERMS))

    query = " ".join(g for g in groups if g).strip()
    return query or _group(GLOBAL_TERMS)


def _gdelt_location_hint(parsed: dict[str, Any]) -> dict[str, Any] | None:
    target = parsed.get("target_type")
    if target == "country" and parsed.get("country"):
        return {"country": parsed["country"], "basis": "gdelt_country_query_match", "confidence": 0.42}
    if target == "city" and parsed.get("city_location"):
        return {
            "country": parsed["city_location"].get("country_code"),
            "city_location": parsed["city_location"],
            "basis": "gdelt_city_query_match",
            "confidence": 0.55,
        }
    return None


def _cache_key(parsed: dict[str, Any], query: str, max_records: int) -> str:
    end = parse_iso_datetime(parsed.get("date_end")) or datetime.now(timezone.utc)
    bucket = end.replace(minute=(end.minute // 15) * 15, second=0, microsecond=0)
    raw = f"{query}|{parsed.get('date_start')}|{bucket.isoformat()}|{parsed.get('sort')}|{max_records}"
    return "prov:gdelt:" + hashlib.sha1(raw.encode("utf-8")).hexdigest()[:28]


class GdeltProvider(NewsProvider):
    name = "gdelt"
    label = "GDELT DOC 2.0"
    kind = "discovery"

    @property
    def enabled(self) -> bool:
        return bool(self.settings.gdelt_enabled)

    def describe(self) -> dict[str, Any]:
        d = super().describe()
        d.update({
            "description": "Global event-driven news discovery (GDELT Project, open API).",
            "endpoint": GDELT_URL,
            "min_interval_seconds": self.settings.gdelt_min_interval_seconds,
            "max_records": self.settings.gdelt_max_records,
            "rate_limit_policy": "1 request per ~6s (GDELT public API guidance); retries once on HTTP 429.",
        })
        return d

    async def _throttle(self) -> None:
        global _gdelt_last_request
        interval = max(5.0, float(self.settings.gdelt_min_interval_seconds))
        async with _gdelt_lock:
            now = time.monotonic()
            wait = interval - (now - _gdelt_last_request)
            if _gdelt_last_request and wait > 0:
                await asyncio.sleep(wait)
            _gdelt_last_request = time.monotonic()

    async def fetch(self, ctx: ProviderContext) -> ProviderResult:
        started = time.perf_counter()
        parsed = ctx.parsed
        if ctx.settings.demo_mode:
            return ProviderResult(provider=self.name, ok=True, detail={"skipped": "demo_mode"})
        query = build_gdelt_query(parsed)
        max_records = int(self.settings.gdelt_max_records)
        global _gdelt_cooldown_until
        cooldown_left = _gdelt_cooldown_until - time.monotonic()
        if cooldown_left > 0:
            return ProviderResult(
                provider=self.name, articles=[], ok=False, latency_ms=elapsed_ms(started), requests=0, rate_limited=True,
                error=f"GDELT cooldown active after a rate-limit response ({int(cooldown_left)}s remaining); publisher feeds continue to supply coverage.",
                detail={"query": query, "rate_limited": True, "cooldown_seconds_remaining": int(cooldown_left), "skipped": True},
            )
        cache_key = _cache_key(parsed, query, max_records)
        cached = await ctx.cache.get(cache_key)
        if cached:
            articles = [NormalizedArticle.from_dict(d) for d in cached.get("articles", [])]
            return ProviderResult(
                provider=self.name, articles=articles, ok=True, latency_ms=elapsed_ms(started), cache_hit=True,
                detail={"query": query, "cached": True, "rate_limited": False},
            )

        start = parse_iso_datetime(parsed.get("date_start")) or datetime.now(timezone.utc)
        end = parse_iso_datetime(parsed.get("date_end")) or datetime.now(timezone.utc)
        sort = "DateDesc" if parsed.get("sort") == "recency" else "HybridRel"
        params = {
            "query": query,
            "mode": "ArtList",
            "format": "json",
            "maxrecords": str(max_records),
            "sort": sort,
            "startdatetime": start.astimezone(timezone.utc).strftime("%Y%m%d%H%M%S"),
            "enddatetime": end.astimezone(timezone.utc).strftime("%Y%m%d%H%M%S"),
        }
        url = f"{GDELT_URL}?{urlencode(params)}"
        rate_limited = False
        error: str | None = None
        payload: dict[str, Any] | None = None
        attempts = 0
        max_attempts = 2 if self.settings.gdelt_retry_on_rate_limit else 1
        for attempt in range(max_attempts):
            await self._throttle()
            attempts += 1
            try:
                resp = await ctx.client.get(url, timeout=float(self.settings.gdelt_request_timeout_seconds), headers={"Accept": "application/json"})
                text = resp.text or ""
                if resp.status_code == 429 or "Please limit requests" in text[:300]:
                    rate_limited = True
                    error = "GDELT rate limit reached (HTTP 429); the public API allows roughly one request every 5 seconds. Publisher feeds still supply coverage."
                    _gdelt_cooldown_until = time.monotonic() + max(10, int(self.settings.gdelt_rate_limit_cooldown_seconds))
                    if attempt + 1 < max_attempts:
                        await asyncio.sleep(max(5.5, self.settings.gdelt_min_interval_seconds))
                        continue
                    break
                if resp.status_code >= 400:
                    error = f"GDELT returned HTTP {resp.status_code}"
                    break
                stripped = text.strip()
                if not stripped:
                    # GDELT returns an empty body when no articles match.
                    payload = {"articles": []}
                    error = None
                    break
                payload = json.loads(stripped)
                error = None
                break
            except (httpx.TimeoutException, httpx.TransportError) as exc:
                error = f"GDELT request failed: {exc.__class__.__name__} (public endpoint slow or rate limited)"
                break
            except (ValueError, json.JSONDecodeError) as exc:
                error = f"GDELT returned invalid JSON: {exc}"
                break

        latency = elapsed_ms(started)
        if payload is None:
            return ProviderResult(
                provider=self.name, articles=[], ok=False, error=error, latency_ms=latency, requests=attempts,
                rate_limited=rate_limited, detail={"query": query, "rate_limited": rate_limited, "cooldown_seconds": int(self.settings.gdelt_rate_limit_cooldown_seconds) if rate_limited else 0},
            )

        articles: list[NormalizedArticle] = []
        seen: set[str] = set()
        hint = _gdelt_location_hint(parsed)
        raw_articles = payload.get("articles") or []
        for item in raw_articles:
            title = clean_text(item.get("title") or "", max_len=400)
            url_raw = (item.get("url") or "").strip()
            if not title or not url_raw.startswith(("http://", "https://")):
                continue
            canonical = canonicalize_url(url_raw)
            if canonical in seen:
                continue
            seen.add(canonical)
            domain = domain_of(url_raw)
            profile = source_profile(domain)
            lang_name = (item.get("language") or "").strip().lower()
            lang = LANGUAGE_MAP.get(lang_name, lang_name[:2] if lang_name else "en")
            published = None
            seen_date = item.get("seendate") or ""
            try:
                published = datetime.strptime(seen_date, "%Y%m%dT%H%M%SZ").replace(tzinfo=timezone.utc)
            except ValueError:
                published = None
            publisher_country = None
            sc = item.get("sourcecountry") or ""
            if sc:
                aliases = ctx.gz.country_aliases.get(normalize_match(sc)) if ctx.gz else None
                if aliases:
                    publisher_country = aliases[0]
            image = (item.get("socialimage") or "").strip()
            if not image.startswith(("http://", "https://")):
                image = None
            articles.append(NormalizedArticle(
                title=title, original_title=title, summary=None, source_name=profile["name"],
                source_url=canonical, provider=self.name, published_at=published, language=lang,
                publisher_country=publisher_country, image_url=image, feed_tier=profile["tier"],
                feed_official=profile["official"], provider_location_hint=hint,
                raw={"domain": domain, "sourcecountry": sc, "gdelt_language": item.get("language"), "seendate": seen_date, "gdelt_url": item.get("url")},
            ))

        detail = {
            "query": query,
            "sort": sort,
            "raw_returned": len(raw_articles),
            "normalized": len(articles),
            "rate_limited": rate_limited,
            "window": {"start": parsed.get("date_start"), "end": parsed.get("date_end")},
        }
        result = ProviderResult(
            provider=self.name, articles=articles[:max_records], ok=True, error=None, latency_ms=latency,
            requests=attempts, rate_limited=rate_limited, detail=detail,
        )
        await ctx.cache.set(cache_key, {"articles": [a.to_dict() for a in result.articles]}, ttl=self.settings.provider_cache_ttl_seconds)
        return result
