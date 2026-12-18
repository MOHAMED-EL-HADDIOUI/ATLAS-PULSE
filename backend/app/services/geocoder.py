"""Geocoding adapter chain: offline GeoNames gazetteer first, optional OSM/Nominatim fallback.

Coordinates are only ever produced by a real geocoder. Remote lookups are rate
limited to <= 1 request / second, cached, and constrained to the expected country.
"""
from __future__ import annotations

import asyncio
import hashlib
import logging
import time
from typing import Any

import httpx

from ..config import Settings
from ..registry.catalog import get_country
from ..registry.gazetteer import (
    admin1_to_location,
    city_to_location,
    country_marker_location,
    get_gazetteer,
)
from ..text import normalize_match, truncate

logger = logging.getLogger(__name__)

_PRECISION_ORDER = {"venue": 5, "district": 4, "city": 3, "region": 2, "country": 1}


class Geocoder:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self._lock = asyncio.Lock()
        self._last_remote = 0.0
        self._tz_finder = None
        self.stats = {"gazetteer": 0, "remote": 0, "failed": 0, "cache_hits": 0, "remote_requests": 0}

    @property
    def remote_enabled(self) -> bool:
        return bool(
            self.settings.geocoding_remote_enabled
            and self.settings.geocoding_provider.lower() in ("openstreetmap", "osm", "nominatim")
        )

    def _timezone_for(self, lat: float, lon: float, fallback: str | None = None) -> str | None:
        try:
            if self._tz_finder is None:
                from timezonefinder import TimezoneFinder

                self._tz_finder = TimezoneFinder()
            return self._tz_finder.timezone_at(lat=lat, lng=lon) or fallback
        except Exception:
            return fallback

    def lookup_offline(self, name: str, country_code: str | None = None) -> dict[str, Any] | None:
        """Exact/alias lookup of a place name in the offline gazetteer."""
        gz = get_gazetteer()
        norm = normalize_match(name)
        if not norm:
            return None
        refs = gz.place_index.get(norm)
        if not refs:
            return None
        cc = country_code.upper() if country_code else None
        city_candidates: list[Any] = []
        for kind, idx in refs:
            if kind == "city":
                city = gz.cities[idx]
                if cc and city.country_code != cc:
                    continue
                city_candidates.append(city)
        if city_candidates:
            # Prefer capital / larger city when homonyms exist.
            city = max(city_candidates, key=lambda c: (c.capital_rank * 2 + (c.population or 0) / 1_000_000))
            # Accuracy guard: if a country was supplied and no candidate is in it, refuse.
            return city_to_location(city, evidence={"matched_text": name, "field": "assistant_extraction"}, confidence=0.76, source="gazetteer:geonames")
        for kind, idx in refs:
            if kind == "region":
                a1 = gz.admin1[gz._admin_keys[idx]]
                if cc and a1.country_code != cc:
                    continue
                loc = admin1_to_location(a1, confidence=0.62, evidence={"matched_text": name, "field": "assistant_extraction"})
                if loc:
                    return loc
        for kind, idx in refs:
            if kind == "country":
                    code = gz._country_codes[idx]
                    if cc and code != cc:
                        continue
                    loc = country_marker_location(code, confidence=0.55, source="gazetteer:country_centroid", evidence={"matched_text": name, "field": "assistant_extraction"})
                    if loc:
                        return loc
        return None

    async def geocode_remote(
        self, name: str, *, country_code: str | None = None, city_hint: str | None = None,
        precision_hint: str | None = None, client: httpx.AsyncClient | None = None, cache: Any = None,
    ) -> dict[str, Any] | None:
        if not self.remote_enabled:
            return None
        country = get_country(country_code) if country_code else None
        country_name = country["name"] if country else ""
        parts = [name.strip()]
        if city_hint and normalize_match(city_hint) not in normalize_match(name):
            parts.append(city_hint)
        if country_name:
            parts.append(country_name)
        query = ", ".join(p for p in parts if p)
        key = "geo:osm:" + hashlib.sha1(f"{normalize_match(query)}|{(country_code or '').upper()}|{precision_hint or ''}".encode("utf-8")).hexdigest()[:28]
        if cache is not None:
            cached = await cache.get(key)
            if cached is not None:
                self.stats["cache_hits"] += 1
                return cached or None
        if client is None:
            return None
        async with self._lock:
            wait = float(self.settings.nominatim_min_interval_seconds) - (time.monotonic() - self._last_remote)
            if self._last_remote and wait > 0:
                await asyncio.sleep(wait)
            self._last_remote = time.monotonic()
            self.stats["remote_requests"] += 1
            params: dict[str, Any] = {
                "q": query, "format": "jsonv2", "limit": 3, "addressdetails": 1,
                "accept-language": "en,fr,ar",
            }
            if country_code:
                params["countrycodes"] = country_code.lower()
            try:
                resp = await client.get(
                    self.settings.nominatim_url.rstrip("/") + "/search",
                    params=params,
                    headers={"User-Agent": self.settings.nominatim_user_agent, "Accept": "application/json"},
                    timeout=10.0,
                )
                if resp.status_code != 200:
                    logger.info("Nominatim HTTP %s for %r", resp.status_code, query)
                    if cache is not None:
                        await cache.set(key, {}, ttl=1800)
                    return None
                data = resp.json()
            except Exception as exc:
                logger.info("Nominatim lookup failed for %r: %s", query, exc)
                return None

        result = self._parse_nominatim(data, name, country_code, precision_hint)
        if cache is not None:
            await cache.set(key, result or {}, ttl=self.settings.geocode_cache_ttl_seconds if result else 3600)
        if result:
            self.stats["remote"] += 1
        else:
            self.stats["failed"] += 1
        return result

    def _parse_nominatim(self, data: Any, requested_name: str, country_code: str | None, precision_hint: str | None) -> dict[str, Any] | None:
        if not isinstance(data, list):
            return None
        cc = country_code.upper() if country_code else None
        for item in data:
            try:
                lat = float(item.get("lat"))
                lon = float(item.get("lon"))
            except (TypeError, ValueError):
                continue
            if not (-90 <= lat <= 90 and -180 <= lon <= 180):
                continue
            address = item.get("address") or {}
            item_cc = (address.get("country_code") or "").upper()
            if cc and item_cc and item_cc != cc:
                continue
            addresstype = (item.get("addresstype") or item.get("type") or "").lower()
            category = (item.get("category") or item.get("class") or "").lower()
            if precision_hint in ("venue", "district") and category in ("building", "amenity", "tourism", "leisure", "office", "historic", "shop"):
                precision = "venue"
            elif addresstype in ("city", "town", "village", "municipality", "hamlet"):
                precision = "city"
            elif addresstype in ("suburb", "quarter", "neighbourhood", "neighborhood", "borough", "city_district", "district"):
                precision = "district"
            elif addresstype in ("state", "province", "region", "county", "state_district"):
                precision = "region"
            elif addresstype == "country":
                precision = "country"
            elif category in ("highway", "place", "boundary"):
                precision = "district" if category == "highway" else "city"
            else:
                precision = "venue" if precision_hint == "venue" else "district"
            # Never claim a finer precision than the requested level.
            if precision_hint in _PRECISION_ORDER and _PRECISION_ORDER.get(precision, 0) > _PRECISION_ORDER.get(precision_hint, 5):
                precision = precision_hint
            display = item.get("display_name") or requested_name
            name = item.get("name") or display.split(",")[0].strip() or requested_name
            admin1 = address.get("state") or address.get("region") or address.get("province")
            parent_city = (
                address.get("city") or address.get("town") or address.get("village")
                or address.get("municipality") or address.get("city_district")
            )
            osm_type = item.get("osm_type") or "x"
            osm_id = item.get("osm_id") or hashlib.sha1(f"{lat},{lon}".encode()).hexdigest()[:8]
            confidence = 0.82 if precision == "venue" else (0.76 if precision in ("district", "city") else 0.62)
            return {
                "id": f"osm-{osm_type}-{osm_id}",
                "name": name,
                "admin1": admin1,
                "country_code": (item_cc or cc or "").upper() or None,
                "city": parent_city,
                "latitude": round(lat, 5),
                "longitude": round(lon, 5),
                "precision": precision,
                "confidence": round(confidence, 2),
                "timezone": self._timezone_for(lat, lon, (get_country(cc) or {}).get("timezone") if cc else None),
                "geoname_id": None,
                "population": None,
                "source": "openstreetmap:nominatim",
                "evidence": {"matched_text": requested_name, "field": "assistant_extraction", "geocoder_display_name": truncate(display, 180)},
            }
        return None

    async def geocode_name(
        self, name: str, *, country_code: str | None = None, city_hint: str | None = None,
        precision_hint: str | None = None, client: httpx.AsyncClient | None = None, cache: Any = None,
    ) -> dict[str, Any] | None:
        """Geocode an extracted place name: offline gazetteer first, then remote if needed."""
        refs = get_gazetteer().place_index.get(normalize_match(name))
        wants_finer = precision_hint in ("venue", "district")
        if refs and not wants_finer:
            offline = self.lookup_offline(name, country_code)
            if offline:
                self.stats["gazetteer"] += 1
                return offline
        if self.remote_enabled:
            remote = await self.geocode_remote(name, country_code=country_code, city_hint=city_hint, precision_hint=precision_hint, client=client, cache=cache)
            if remote:
                return remote
        if refs:
            offline = self.lookup_offline(name, country_code)
            if offline:
                self.stats["gazetteer"] += 1
                return offline
        return None
