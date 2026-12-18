"""Lightweight OpenGraph/description metadata reader for articles without excerpts.

Not a scraper: it reads only standard <meta> description tags for discovery
articles (typically GDELT records that carry a headline and URL but no excerpt),
with strict timeouts, size limits and SSRF guards. Failure is always non-fatal.
"""
from __future__ import annotations

import asyncio
import ipaddress
import logging
import socket
from html.parser import HTMLParser
from typing import Any
from urllib.parse import urljoin, urlsplit

import httpx

from ..text import clean_text, domain_of
from .location_extractor import sanitize_evidence_text

logger = logging.getLogger(__name__)

_UA = "Mozilla/5.0 (compatible; AtlasPulseMetadataReader/1.0; +https://github.com/)"
_MAX_BYTES = 220_000
_MAX_REDIRECTS = 2


class _MetaParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.meta: dict[str, str] = {}
        self.title_parts: list[str] = []
        self._in_title = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        t = tag.lower()
        if t == "title":
            self._in_title = True
            return
        if t != "meta":
            return
        a = {k.lower(): (v or "") for k, v in attrs}
        key = (a.get("property") or a.get("name") or a.get("itemprop") or "").lower().strip()
        content = a.get("content") or ""
        if key and content and key not in self.meta:
            self.meta[key] = content

    def handle_endtag(self, tag: str) -> None:
        if tag.lower() == "title":
            self._in_title = False

    def handle_data(self, data: str) -> None:
        if self._in_title and len(self.title_parts) < 6:
            self.title_parts.append(data)


def _host_is_public(host: str) -> bool:
    if not host:
        return False
    low = host.lower().rstrip(".")
    if low in ("localhost", "localhost.localdomain") or low.endswith((".local", ".internal", ".localhost")):
        return False
    try:
        infos = socket.getaddrinfo(low, None, proto=socket.IPPROTO_TCP)
    except socket.gaierror:
        return False
    for info in infos:
        addr = info[4][0]
        try:
            ip = ipaddress.ip_address(addr)
        except ValueError:
            return False
        if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped:
            ip = ip.ipv4_mapped
        if not ip.is_global or ip.is_multicast or ip.is_reserved or ip.is_loopback or ip.is_link_local or ip.is_private or ip.is_unspecified:
            return False
    return True


async def is_public_http_url(url: str) -> bool:
    try:
        parts = urlsplit(url)
    except Exception:
        return False
    if parts.scheme not in ("http", "https") or not parts.hostname:
        return False
    host = parts.hostname
    try:
        ip = ipaddress.ip_address(host)
        return ip.is_global and not (ip.is_multicast or ip.is_reserved or ip.is_loopback or ip.is_link_local or ip.is_private)
    except ValueError:
        pass
    return await asyncio.to_thread(_host_is_public, host)


def parse_meta_html(html_text: str) -> dict[str, str]:
    parser = _MetaParser()
    try:
        parser.feed(html_text[: _MAX_BYTES * 4])
        parser.close()
    except Exception:
        pass
    m = parser.meta
    desc = (
        m.get("og:description") or m.get("twitter:description") or m.get("description") or ""
    )
    title = m.get("og:title") or m.get("twitter:title") or clean_text("".join(parser.title_parts)) or ""
    out: dict[str, str] = {}
    if desc:
        out["description"] = clean_text(desc, max_len=900)
    if title:
        out["title"] = clean_text(title, max_len=400)
    for key in ("og:site_name", "article:published_time", "article:modified_time"):
        if m.get(key):
            out[key.replace(":", "_")] = clean_text(m[key], max_len=160)
    return out


async def fetch_page_metadata(url: str, client: httpx.AsyncClient, timeout: float = 4.0) -> dict[str, Any]:
    current = url
    for _hop in range(_MAX_REDIRECTS + 1):
        if not await is_public_http_url(current):
            return {"status": "blocked", "reason": "non_public_url"}
        try:
            async with client.stream(
                "GET", current, timeout=timeout, follow_redirects=False,
                headers={"User-Agent": _UA, "Accept": "text/html,application/xhtml+xml;q=0.8,*/*;q=0.2"},
            ) as resp:
                if resp.status_code in (301, 302, 303, 307, 308):
                    loc = resp.headers.get("location")
                    if not loc:
                        return {"status": "error", "reason": "redirect_without_location"}
                    current = urljoin(current, loc)
                    continue
                if resp.status_code >= 400:
                    return {"status": "error", "reason": f"http_{resp.status_code}"}
                ctype = (resp.headers.get("content-type") or "").lower()
                if "html" not in ctype and "xml" not in ctype:
                    return {"status": "error", "reason": "non_html"}
                chunks: list[bytes] = []
                total = 0
                async for chunk in resp.aiter_bytes():
                    chunks.append(chunk)
                    total += len(chunk)
                    if total >= _MAX_BYTES:
                        break
                raw = b"".join(chunks)[:_MAX_BYTES]
                # Use declared charset or default UTF-8 with replacement.
                html_text = raw.decode(resp.encoding or "utf-8", errors="replace")
                meta = parse_meta_html(html_text)
                return {"status": "ok", "url": current, **meta}
        except httpx.TimeoutException:
            return {"status": "error", "reason": "timeout"}
        except httpx.HTTPError as exc:
            return {"status": "error", "reason": exc.__class__.__name__}
        except Exception as exc:
            return {"status": "error", "reason": exc.__class__.__name__}
    return {"status": "error", "reason": "too_many_redirects"}


class ArticleEnricher:
    def __init__(self, concurrency: int = 6, timeout: float = 3.8) -> None:
        self.semaphore = asyncio.Semaphore(concurrency)
        self.timeout = timeout

    async def enrich(self, articles: list[dict[str, Any]], client: httpx.AsyncClient) -> dict[str, int]:
        """Fetch metadata for articles without excerpts; mutates dicts in place."""
        targets = [
            a for a in articles
            if not a.get("summary") and (a.get("source_url") or "").startswith(("http://", "https://"))
        ]

        async def one(art: dict[str, Any]) -> tuple[bool, bool]:
            async with self.semaphore:
                meta = await fetch_page_metadata(art["source_url"], client, timeout=self.timeout)
            art["enrichment"] = {"metadata_reader": {k: v for k, v in meta.items() if k != "url"}}
            if meta.get("status") == "ok" and meta.get("description"):
                desc = sanitize_evidence_text(meta["description"], art.get("source_name"), art.get("source_url"))
                if len(desc) >= 30:
                    art["summary"] = desc[:900]
                    art["summary_source"] = "opengraph_metadata"
                    return True, True
            return False, True

        if not targets:
            return {"attempted": 0, "succeeded": 0, "failed": 0}
        results = await asyncio.gather(*(one(a) for a in targets), return_exceptions=True)
        ok = sum(1 for r in results if isinstance(r, tuple) and r[0])
        return {"attempted": len(targets), "succeeded": ok, "failed": len(targets) - ok}
