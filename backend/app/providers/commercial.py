"""Optional commercial news API provider (NewsAPI-compatible). Disabled without a key."""
from __future__ import annotations

import hashlib
import logging
import time
from datetime import datetime, timezone
from typing import Any

from ..text import canonicalize_url, clean_text, detect_language, domain_of, parse_iso_datetime, source_name_from_domain
from .base import NormalizedArticle, NewsProvider, ProviderContext, ProviderResult, elapsed_ms

logger = logging.getLogger(__name__)


class CommercialProvider(NewsProvider):
    name = "commercial"
    label = "Commercial news API (optional)"
    kind = "commercial"

    @property
    def enabled(self) -> bool:
        return bool(self.settings.commercial_configured and not self.settings.demo_mode)

    def describe(self) -> dict[str, Any]:
        d = super().describe()
        d.update({
            "requires_key": True,
            "configured": bool(self.settings.commercial_configured),
            "description": "Optional NewsAPI-compatible provider. Configure NEWSAPI_KEY to enable; the rest of the platform works without it.",
            "base_url": self.settings.newsapi_base_url,
        })
        return d

    def _build_params(self, parsed: dict[str, Any]) -> dict[str, str] | None:
        parts: list[str] = []
        if parsed.get("target_type") == "country":
            c = parsed.get("country_name") or parsed.get("country") or ""
            if c:
                parts.append(f'"{c}"')
        elif parsed.get("target_type") == "city" and parsed.get("city"):
            parts.append(f'"{parsed["city"]}"')
        elif parsed.get("target_type") == "region" and parsed.get("region_name"):
            parts.append(f'"{parsed["region_name"]}"')
        if parsed.get("categories"):
            cat = parsed["categories"][0]
        else:
            cat = None
        if parsed.get("keywords"):
            parts.extend(parsed["keywords"][:4])
        if not parts:
            parts = ["world news", "breaking", "crisis", "election", "ceasefire"][:1]
        query = " AND ".join(parts) if len(parts) <= 1 else "(" + " OR ".join(parts) + ")"
        params = {
            "q": query[:480],
            "from": (parsed.get("date_start") or "")[:19] + "Z" if parsed.get("date_start") else "",
            "to": (parsed.get("date_end") or "")[:19] + "Z" if parsed.get("date_end") else "",
            "language": (parsed.get("output_language") if parsed.get("output_language") in ("en", "fr", "ar") else "") or "",
            "sortBy": "publishedAt",
            "pageSize": "50",
            "apiKey": self.settings.newsapi_key.strip(),
        }
        return {k: v for k, v in params.items() if v}

    async def fetch(self, ctx: ProviderContext) -> ProviderResult:
        started = time.perf_counter()
        if not self.enabled:
            return ProviderResult(provider=self.name, ok=True, detail={"disabled": True, "reason": "NEWSAPI_KEY not configured"})
        params = self._build_params(ctx.parsed)
        assert params is not None
        cache_key = "prov:commercial:" + hashlib.sha1(repr(sorted(params.items())).encode()).hexdigest()[:26]
        cached = await ctx.cache.get(cache_key)
        if cached:
            return ProviderResult(provider=self.name, articles=[NormalizedArticle.from_dict(d) for d in cached.get("articles", [])], ok=True, latency_ms=elapsed_ms(started), cache_hit=True, detail={"cached": True})

        url = self.settings.newsapi_base_url.rstrip("/") + "/everything"
        attempts = 1
        try:
            resp = await ctx.client.get(url, params=params, timeout=15.0)
            attempts = 1
            if resp.status_code >= 400:
                # Never echo the API key embedded in the request URL.
                return ProviderResult(provider=self.name, ok=False, error=f"Commercial news API returned HTTP {resp.status_code}", latency_ms=elapsed_ms(started), requests=attempts, detail={"configured": True})
            payload = resp.json()
        except Exception as exc:
            return ProviderResult(provider=self.name, ok=False, error=f"Commercial news API failed: {exc.__class__.__name__}", latency_ms=elapsed_ms(started), requests=attempts, detail={"configured": True})

        articles: list[NormalizedArticle] = []
        seen: set[str] = set()
        for item in (payload.get("articles") or []):
            title = clean_text(item.get("title") or "", max_len=400)
            link = (item.get("url") or "").strip()
            if not title or not link.startswith(("http://", "https://")) or title.lower().startswith("[removed]"):
                continue
            canonical = canonicalize_url(link)
            if canonical in seen:
                continue
            seen.add(canonical)
            domain = domain_of(link)
            src = item.get("source") or {}
            desc = clean_text(item.get("description") or item.get("content") or "", max_len=900) or None
            published = parse_iso_datetime(item.get("publishedAt"))
            articles.append(NormalizedArticle(
                title=title, original_title=title, summary=desc, source_name=clean_text(src.get("name") or "", max_len=160) or source_name_from_domain(domain),
                source_url=canonical, provider=self.name, published_at=published,
                language=detect_language((title or "") + " " + (desc or "")), image_url=item.get("urlToImage"),
                raw={"domain": domain, "author": item.get("author")},
            ))
        articles = articles[:int(self.settings.max_articles_per_provider)]
        result = ProviderResult(provider=self.name, articles=articles, ok=True, latency_ms=elapsed_ms(started), requests=attempts, detail={"configured": True, "returned": len(articles)})
        await ctx.cache.set(cache_key, {"articles": [a.to_dict() for a in articles]}, ttl=self.settings.provider_cache_ttl_seconds)
        return result
