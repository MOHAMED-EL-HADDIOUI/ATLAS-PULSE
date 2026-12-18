"""RSS / Atom publisher-feed provider (also the base for official feeds)."""
from __future__ import annotations

import asyncio
import calendar
import hashlib
import logging
import re
import time
from datetime import datetime, timedelta, timezone
from typing import Any
from urllib.parse import urljoin

import feedparser
import httpx

from ..registry.feeds import select_feeds, source_profile
from ..text import canonicalize_url, clean_text, domain_of, parse_iso_datetime
from .base import NormalizedArticle, NewsProvider, ProviderContext, ProviderResult, elapsed_ms

logger = logging.getLogger(__name__)

RSS_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0 Safari/537.36",
    "Accept": "application/rss+xml, application/atom+xml, application/xml;q=0.9, text/xml;q=0.8, */*;q=0.5",
}
_IMG_RE = re.compile(r"<img[^>]+src=[\"']([^\"']+)[\"']", re.IGNORECASE)
_MAX_ITEMS_PER_FEED = 12


def _parse_entry_date(entry: Any) -> tuple[datetime | None, str | None]:
    for key in ("published_parsed", "updated_parsed", "created_parsed"):
        parsed = entry.get(key)
        if parsed:
            try:
                ts = calendar.timegm(parsed)
                return datetime.fromtimestamp(ts, tz=timezone.utc), None
            except (ValueError, OverflowError, TypeError):
                continue
    from email.utils import parsedate_to_datetime

    for key in ("published", "updated", "created", "pubDate"):
        raw = entry.get(key)
        if not raw:
            continue
        try:
            dt = parsedate_to_datetime(raw)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            return dt.astimezone(timezone.utc), None
        except Exception:
            continue
    return None, "missing_date"


def _entry_image(entry: Any, summary_html: str, link: str) -> str | None:
    candidates: list[str] = []
    for thumb in entry.get("media_thumbnail") or []:
        if isinstance(thumb, dict) and thumb.get("url"):
            candidates.append(thumb["url"])
    for media in entry.get("media_content") or []:
        if isinstance(media, dict) and media.get("url"):
            medium = (media.get("medium") or "").lower()
            mime = (media.get("type") or "").lower()
            if medium in ("", "image") and (mime.startswith("image") or not mime):
                candidates.append(media["url"])
    for enc in entry.get("enclosures") or []:
        if isinstance(enc, dict) and enc.get("href"):
            if (enc.get("type") or "").startswith("image"):
                candidates.append(enc["href"])
    for lnk in entry.get("links") or []:
        if isinstance(lnk, dict) and lnk.get("rel") == "enclosure" and (lnk.get("type") or "").startswith("image") and lnk.get("href"):
            candidates.append(lnk["href"])
    if not candidates:
        m = _IMG_RE.search(summary_html or "")
        if m:
            candidates.append(m.group(1))
    for cand in candidates:
        cand = (cand or "").strip()
        if not cand:
            continue
        if cand.startswith("//"):
            cand = "https:" + cand
        elif cand.startswith("/"):
            cand = urljoin(link, cand)
        if cand.startswith(("http://", "https://")):
            return cand
    return None


def _entry_excerpt_html(entry: Any) -> str:
    if entry.get("summary"):
        return str(entry.get("summary") or "")
    content = entry.get("content")
    if isinstance(content, list) and content:
        first = content[0]
        if isinstance(first, dict) and first.get("value"):
            return str(first["value"])
    if entry.get("description"):
        return str(entry.get("description"))
    return ""


class RssProvider(NewsProvider):
    name = "rss"
    label = "Publisher RSS / Atom feeds"
    kind = "feeds"
    only_official: bool | None = False

    @property
    def enabled(self) -> bool:
        return bool(self.settings.rss_enabled)

    def describe(self) -> dict[str, Any]:
        from ..registry.feeds import all_feeds

        feeds = all_feeds()
        official = sum(1 for f in feeds if f.get("official"))
        d = super().describe()
        d.update({
            "description": "Direct publisher-provided RSS/Atom feeds (no HTML scraping).",
            "feeds_registered": len(feeds) - official,
            "official_feeds_registered": official,
            "max_concurrency": self.settings.rss_max_concurrency,
            "languages": sorted({f["language"] for f in feeds if not f.get("official")}),
        })
        return d

    def _select(self, parsed: dict[str, Any]) -> list[dict[str, Any]]:
        return select_feeds(parsed, official=self.only_official)

    def _cache_key(self, feeds: list[dict[str, Any]], parsed: dict[str, Any]) -> str:
        end = parse_iso_datetime(parsed.get("date_end")) or datetime.now(timezone.utc)
        bucket = end.replace(minute=(end.minute // 15) * 15, second=0, microsecond=0)
        raw = f"{self.name}|{'|'.join(f['id'] for f in feeds)}|{bucket.isoformat()}"
        return f"prov:{self.name}:" + hashlib.sha1(raw.encode("utf-8")).hexdigest()[:28]

    async def fetch(self, ctx: ProviderContext) -> ProviderResult:
        started = time.perf_counter()
        if ctx.settings.demo_mode:
            return ProviderResult(provider=self.name, ok=True, detail={"skipped": "demo_mode"})
        feeds = self._select(ctx.parsed)
        if not feeds:
            return ProviderResult(provider=self.name, ok=True, detail={"feeds_selected": 0, "message": "No feeds configured for this scope"})

        cache_key = self._cache_key(feeds, ctx.parsed)
        cached = await ctx.cache.get(cache_key)
        if cached:
            articles = [NormalizedArticle.from_dict(d) for d in cached.get("articles", [])]
            return ProviderResult(
                provider=self.name, articles=articles, ok=True, latency_ms=elapsed_ms(started), cache_hit=True,
                detail={"feeds_selected": len(feeds), "feeds_ok": cached.get("feeds_ok", len(feeds)), "feeds_failed": cached.get("feeds_failed", 0), "cached": True},
            )

        semaphore = asyncio.Semaphore(max(1, int(self.settings.rss_max_concurrency)))

        async def fetch_feed(feed: dict[str, Any]) -> tuple[dict[str, Any], list[NormalizedArticle], str | None]:
            url = feed["url"]
            async with semaphore:
                try:
                    resp = await ctx.client.get(url, headers=RSS_HEADERS, timeout=8.0, follow_redirects=True)
                    if resp.status_code >= 400:
                        return feed, [], f"HTTP {resp.status_code}"
                    raw = resp.content
                    if len(raw) > 6_000_000:
                        raw = raw[:6_000_000]
                    parsed_feed = await asyncio.to_thread(feedparser.parse, raw)
                    entries = parsed_feed.get("entries") or []
                    if not entries and getattr(parsed_feed, "bozo", False) and not (parsed_feed.get("feed") or {}).get("title"):
                        return feed, [], "Unparseable feed document"
                    items: list[NormalizedArticle] = []
                    seen_links: set[str] = set()
                    for entry in entries[:_MAX_ITEMS_PER_FEED]:
                        link = (entry.get("link") or "").strip()
                        title = clean_text(entry.get("title") or "", max_len=400)
                        if not link.startswith(("http://", "https://")) or not title:
                            continue
                        canonical = canonicalize_url(link)
                        if canonical in seen_links:
                            continue
                        seen_links.add(canonical)
                        summary_html = _entry_excerpt_html(entry)
                        excerpt = clean_text(summary_html, max_len=900)
                        if excerpt and len(excerpt) > 20:
                            excerpt = excerpt.rstrip()
                        else:
                            excerpt = None
                        image = _entry_image(entry, summary_html, link)
                        published, date_note = _parse_entry_date(entry)
                        raw_extra: dict[str, Any] = {"feed_id": feed["id"], "feed_title": (parsed_feed.get("feed") or {}).get("title")}
                        if date_note:
                            raw_extra["date_note"] = date_note
                        if published is not None:
                            now = datetime.now(timezone.utc)
                            if published > now.replace(microsecond=0) + timedelta(hours=2):
                                raw_extra["date_anomaly"] = "future"
                                raw_extra["original_published_at"] = published.isoformat()
                                published = None
                        items.append(NormalizedArticle(
                            title=title, original_title=title, summary=excerpt, source_name=feed["name"],
                            source_url=canonical, provider=self.name, published_at=published,
                            updated_at=None, language=feed["language"], publisher_country=(feed["countries"][0] if feed["countries"] else None),
                            category_hint=feed.get("category_focus"), image_url=image, feed_id=feed["id"],
                            feed_country=(feed["countries"][0] if feed["countries"] else None), feed_official=bool(feed.get("official")),
                            feed_tier=feed.get("tier"), feed_scope=feed.get("scope"), raw=raw_extra,
                        ))
                    return feed, items, None
                except httpx.TimeoutException:
                    return feed, [], "timeout"
                except httpx.HTTPError as exc:
                    return feed, [], exc.__class__.__name__
                except Exception as exc:  # defensive: a broken feed must never break a search
                    logger.debug("feed %s failed: %s", feed["id"], exc)
                    return feed, [], f"parse_error:{exc.__class__.__name__}"

        results = await asyncio.gather(*(fetch_feed(f) for f in feeds))
        all_articles: list[NormalizedArticle] = []
        errors: list[dict[str, str]] = []
        ok_feeds = 0
        for feed, items, err in results:
            if err:
                errors.append({"feed": feed["id"], "source": feed["name"], "error": err})
            else:
                ok_feeds += 1
                all_articles.extend(items)

        # Prefer fresh, dated items; undated entries fall to the end.
        def sort_key(a: NormalizedArticle):
            return (a.published_at is not None, a.published_at or datetime.min.replace(tzinfo=timezone.utc))

        all_articles.sort(key=sort_key, reverse=True)
        max_items = 40 if self.only_official else int(self.settings.max_articles_per_provider)
        all_articles = all_articles[:max_items]

        latency = elapsed_ms(started)
        all_failed = ok_feeds == 0 and len(feeds) > 0
        error = None
        if all_failed:
            error = f"All {len(feeds)} feeds failed (e.g. {errors[0]['error'] if errors else 'unknown'})"
        detail: dict[str, Any] = {
            "feeds_selected": len(feeds),
            "feeds_ok": ok_feeds,
            "feeds_failed": len(errors),
            "errors": errors[:10],
            "raw_articles": sum(len(r[1]) for r in results),
            "returned": len(all_articles),
        }
        result = ProviderResult(
            provider=self.name, articles=all_articles, ok=not all_failed, error=error, latency_ms=latency,
            requests=len(feeds), detail=detail,
        )
        if not all_failed:
            await ctx.cache.set(cache_key, {
                "articles": [a.to_dict() for a in all_articles],
                "feeds_ok": ok_feeds, "feeds_failed": len(errors),
            }, ttl=self.settings.provider_cache_ttl_seconds)
        return result
