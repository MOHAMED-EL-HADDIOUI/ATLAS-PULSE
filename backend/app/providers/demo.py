"""Demo provider: clearly labelled sample records for offline / UI demonstration.

Demo articles are never mixed with live reporting: when DEMO_MODE is enabled the
orchestrator runs only this provider, every record carries `is_demo=true`, and
the UI displays a persistent DEMO banner.
"""
from __future__ import annotations

import json
import time
from datetime import datetime, timedelta, timezone
from typing import Any

from ..config import DATA_DIR
from ..registry.catalog import get_region
from ..text import canonicalize_url, domain_of
from .base import NormalizedArticle, NewsProvider, ProviderContext, ProviderResult, elapsed_ms


class DemoProvider(NewsProvider):
    name = "demo"
    label = "Demo fixture provider"
    kind = "demo"

    @property
    def enabled(self) -> bool:
        return bool(self.settings.demo_mode)

    def describe(self) -> dict[str, Any]:
        d = super().describe()
        d.update({
            "enabled": self.enabled,
            "description": "Clearly labelled DEMO sample records used only when DEMO_MODE=true. Never presented as live reporting.",
        })
        return d

    def fetch_sync(self, parsed: dict[str, Any], now: datetime | None = None) -> list[NormalizedArticle]:
        raw = json.loads((DATA_DIR / "demo_articles.json").read_text(encoding="utf-8"))
        now = now or datetime.now(timezone.utc)
        target = parsed.get("target_type", "global")
        country = parsed.get("country")
        city = (parsed.get("city") or "").lower()
        region = parsed.get("region")
        cats = set(parsed.get("categories") or [])
        region_codes = set(get_region(region)["country_codes"]) if region and get_region(region) else set()

        out: list[NormalizedArticle] = []
        for item in raw:
            if target == "country" and item["country"] != country:
                continue
            if target == "city" and (item["country"] != country or item["city"].lower() != city):
                continue
            if target == "region":
                if item["country"] not in region_codes and item.get("region") != region:
                    continue
            if cats and item.get("category") not in cats:
                continue
            published = now - timedelta(hours=float(item["offset_hours"]))
            domain = item.get("domain") or "demo.atlaspulse.local"
            url = canonicalize_url(f"https://{domain}/{item['id']}")
            out.append(NormalizedArticle(
                id=item["id"], title=item["title"], original_title=item["title"], summary=item["summary"],
                source_name=item["source_name"], source_url=url, provider=self.name, published_at=published,
                language=item.get("language", "en"), publisher_country=item.get("country"),
                category_hint=item.get("category"), image_url=None, is_demo=True, feed_id="demo",
                feed_country=item.get("country"), feed_official=False, feed_tier=2, feed_scope="demo",
                raw={"demo": True, "domain": domain, "category_hint": item.get("category")},
            ))
        out.sort(key=lambda a: a.published_at or now, reverse=True)
        return out

    async def fetch(self, ctx: ProviderContext) -> ProviderResult:
        started = time.perf_counter()
        if not self.settings.demo_mode:
            return ProviderResult(provider=self.name, ok=True, detail={"disabled": True, "reason": "DEMO_MODE=false"})
        articles = self.fetch_sync(ctx.parsed)
        return ProviderResult(
            provider=self.name, articles=articles, ok=True, latency_ms=elapsed_ms(started), requests=0,
            detail={"demo": True, "returned": len(articles), "note": "Sample records — not real reporting."},
        )
