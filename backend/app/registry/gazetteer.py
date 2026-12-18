"""GeoNames-backed gazetteer: offline city / region / country resolution.

The gazetteer is the primary geocoder. It never invents coordinates: every city
coordinate comes from GeoNames, every country marker is a Natural Earth label
point (country centroid, never automatically the capital), and admin-1 reference
points come from the region's administrative capital (or largest city).
"""
from __future__ import annotations

import io
import logging
import re
import zipfile
from collections import defaultdict
from dataclasses import dataclass, field
from functools import lru_cache
from typing import Any, Iterator

from ..config import DATA_DIR
from ..text import (
    SOFT_BLOCKED_PLACE_ALIASES,
    _STOPWORDS,
    arabic_prefix_variants,
    normalize_match,
    slugify,
)
from .catalog import get_country, load_countries

logger = logging.getLogger(__name__)

MAX_ALIAS_TOKENS = 8
ARABIC_RE = re.compile(r"[\u0600-\u06FF]")
LATIN_RE = re.compile(r"[A-Za-zÀ-ÿ]")


@dataclass(slots=True)
class City:
    geoname_id: int
    name: str
    ascii_name: str
    country_code: str
    admin1_code: str
    admin1_name: str | None
    latitude: float
    longitude: float
    population: int
    timezone: str | None
    feature_code: str
    location_id: str = ""
    capital_rank: float = 0.0
    primary_aliases: tuple[str, ...] = ()
    aliases: tuple[str, ...] = ()


@dataclass(slots=True)
class Admin1:
    key: str
    country_code: str
    code: str
    name: str
    ascii_name: str
    geoname_id: int | None
    latitude: float = 0.0
    longitude: float = 0.0
    timezone: str | None = None
    location_id: str = ""
    center_source: str = ""


@dataclass(slots=True)
class CityHit:
    city_index: int
    alias: str
    hits: int
    first_pos: int
    in_title: bool


class Gazetteer:
    def __init__(self) -> None:
        self.cities: list[City] = []
        self.admin1: dict[str, Admin1] = {}
        self.country_aliases: dict[str, list[str]] = {}
        # alias -> list of (kind, index) where kind is "city" | "region" | "country"
        self.place_index: dict[str, list[tuple[str, int]]] = defaultdict(list)
        self._loc_id_seen: dict[str, int] = {}
        self._hard_blocked: set[str] = set()
        if self._load_cache():
            self._init_hard_blocks()
            return
        self._load_countries()
        self._load_admin1_and_cities()
        self._build_indexes()
        self._init_hard_blocks()

    def _init_hard_blocks(self) -> None:
        """Aliases that must never resolve as a *city* mention (country/continent names)."""
        continent_aliases = {
            "africa", "europe", "asia", "america", "north america", "south america", "latin america",
            "middle east", "oceania", "world", "global", "mena", "maghreb", "sahel", "gulf", "levant",
            "balkans", "scandinavia", "caribbean", "pacific", "sub saharan africa", "south east asia",
            "central asia", "north africa", "west africa", "east africa", "horn of africa",
        }
        self._hard_blocked = set(self.country_aliases.keys()) | continent_aliases

    # ── optional prebuilt cache (scripts/build_gazetteer_cache.py) ───────────
    @staticmethod
    def _cache_file():
        return DATA_DIR / "gazetteer_cache.pkl.gz"

    @staticmethod
    def _cache_sources() -> list:
        geo = DATA_DIR / "geonames"
        return [DATA_DIR / "countries.json", geo / "cities15000.zip", geo / "admin1CodesASCII.txt"]

    def _load_cache(self) -> bool:
        cache = self._cache_file()
        if not cache.exists():
            return False
        try:
            cache_mtime = cache.stat().st_mtime
            for src in self._cache_sources():
                if src.exists() and src.stat().st_mtime > cache_mtime + 1:
                    return False
            import gzip
            import pickle

            with gzip.open(cache, "rb") as fh:
                data = pickle.load(fh)
            self.cities = data["cities"]
            self.admin1 = data["admin1"]
            self.place_index = defaultdict(list, data["place_index"])
            self.country_aliases = data["country_aliases"]
            self._country_codes = data["country_codes"]
            self._admin_keys = data["admin_keys"]
            self._loc_id_seen = data.get("loc_id_seen", {})
            self._raw_alternates = {}
            logger.info("Gazetteer loaded from prebuilt cache (%d cities)", len(self.cities))
            return True
        except Exception as exc:
            logger.warning("Gazetteer cache unreadable (%s); rebuilding from GeoNames", exc)
            return False

    def write_cache(self) -> None:
        import gzip
        import pickle

        data = {
            "version": 2,
            "cities": self.cities,
            "admin1": self.admin1,
            "place_index": dict(self.place_index),
            "country_aliases": self.country_aliases,
            "country_codes": self._country_codes,
            "admin_keys": self._admin_keys,
            "loc_id_seen": self._loc_id_seen,
        }
        target = self._cache_file()
        tmp = target.with_suffix(".tmp")
        with gzip.open(tmp, "wb", compresslevel=6) as fh:
            pickle.dump(data, fh, protocol=pickle.HIGHEST_PROTOCOL)
        tmp.replace(target)

    # ── loading ──────────────────────────────────────────────────────────────
    def _load_countries(self) -> None:
        for c in load_countries():
            code = c["code"]
            aliases: list[str] = []
            code_like = {c["code"].upper(), (c.get("cca3") or "").upper(), (c.get("ccn3") or "")}
            for raw in c.get("aliases") or []:
                raw_s = (raw or "").strip()
                # ISO codes (AND, ARE, CAN, PER, GEO, MAR …) collide with everyday
                # words; the query parser handles codes explicitly instead.
                if raw_s.upper() in code_like:
                    continue
                if 2 <= len(raw_s) <= 3 and raw_s.isalpha() and raw_s.isupper() and raw_s not in ("UAE", "USA", "UK"):
                    continue
                norm = normalize_match(raw_s)
                if norm == "us":
                    continue
                if len(norm) >= 3 and len(norm.split()) <= MAX_ALIAS_TOKENS:
                    aliases.append(norm)
            for norm in dict.fromkeys(aliases):
                self.country_aliases.setdefault(norm, [])
                if code not in self.country_aliases[norm]:
                    self.country_aliases[norm].append(code)

    def _read_geonames(self) -> tuple[list[list[str]], dict[str, tuple[str, str, int]]]:
        geo_dir = DATA_DIR / "geonames"
        admin_rows: dict[str, tuple[str, str, int]] = {}
        admin_file = geo_dir / "admin1CodesASCII.txt"
        if admin_file.exists():
            for line in admin_file.read_text(encoding="utf-8", errors="ignore").splitlines():
                parts = line.split("\t")
                if len(parts) >= 4:
                    try:
                        admin_rows[parts[0]] = (parts[1], parts[2], int(parts[3]))
                    except ValueError:
                        continue
        city_lines: list[list[str]] = []
        zip_path = geo_dir / "cities15000.zip"
        txt_path = geo_dir / "cities15000.txt"
        if zip_path.exists():
            with zipfile.ZipFile(zip_path) as zf:
                with zf.open("cities15000.txt") as fh:
                    for line in io.TextIOWrapper(fh, encoding="utf-8", errors="ignore"):
                        parts = line.rstrip("\n").split("\t")
                        if len(parts) > 17 and parts[8]:
                            city_lines.append(parts)
        elif txt_path.exists():
            for line in txt_path.read_text(encoding="utf-8", errors="ignore").splitlines():
                parts = line.rstrip("\n").split("\t")
                if len(parts) > 17 and parts[8]:
                    city_lines.append(parts)
        else:
            logger.warning("GeoNames cities15000 data not found in %s; city geocoding disabled", geo_dir)
        return city_lines, admin_rows

    @staticmethod
    def _feature_rank(feature_code: str) -> float:
        return {"PPLC": 1.0, "PPLA": 0.7, "PPLA2": 0.35, "PPLA3": 0.25, "PPLA4": 0.15, "PPLX": 0.1}.get(feature_code, 0.0)

    def _load_admin1_and_cities(self) -> None:
        lines, admin_rows = self._read_geonames()
        existing_countries = {c["code"] for c in load_countries()}

        # Admin-1 records exist even when no city matches yet.
        for key, (name, ascii_name, geoname_id) in admin_rows.items():
            if "." not in key:
                continue
            cc, code = key.split(".", 1)
            if cc not in existing_countries:
                continue
            self.admin1[key] = Admin1(
                key=key, country_code=cc, code=code, name=name, ascii_name=ascii_name,
                geoname_id=geoname_id or None,
                location_id=f"region-{cc.lower()}-{slugify(code) or code.lower()}",
            )

        admin_best: dict[str, tuple[float, float, float, int, str, str | None]] = {}  # key -> (priority, pop, lat, lon, source, tz)
        temp_cities: list[City] = []
        raw_alternates: dict[int, list[str]] = {}
        for p in lines:
            cc = p[8].upper()
            if cc not in existing_countries:
                continue
            try:
                pop = int(p[14] or 0)
            except ValueError:
                pop = 0
            # Keep all populated places; cities15000 is already >= 15k inhabitants.
            try:
                lat, lon = float(p[4]), float(p[5])
            except ValueError:
                continue
            feature_code = p[7]
            admin1_code = p[10] or ""
            a1 = self.admin1.get(f"{cc}.{admin1_code}")
            gid = int(p[0])
            city = City(
                geoname_id=gid, name=p[1], ascii_name=p[2] or p[1], country_code=cc,
                admin1_code=admin1_code, admin1_name=a1.name if a1 else None,
                latitude=lat, longitude=lon, population=pop, timezone=p[17] or None,
                feature_code=feature_code, capital_rank=self._feature_rank(feature_code),
            )
            temp_cities.append(city)
            # Alternate names: keep Latin and Arabic scripts (the query languages plus
            # all Latin-script languages). Additional scripts can be enabled here later.
            if p[3]:
                alts = [a.strip() for a in p[3].split(",") if a.strip() and (LATIN_RE.search(a) or ARABIC_RE.search(a))]
                if alts:
                    raw_alternates[gid] = alts
            if a1 is not None:
                # Prefer the administrative capital (PPLA/PPLC) over larger non-capital cities.
                priority = 2.0 if feature_code in ("PPLC", "PPLA") else (1.0 if feature_code in ("PPLA2", "PPLA3") else 0.0)
                score = (priority, float(pop))
                current = admin_best.get(a1.key)
                if current is None or score > (current[0], current[1]):
                    admin_best[a1.key] = (priority, float(pop), lat, lon, f"gazetteer:{feature_code}", city.timezone or get_country(cc)["timezone"])

        for key, (_, _, lat, lon, source, tz) in admin_best.items():
            a1 = self.admin1[key]
            a1.latitude, a1.longitude = lat, lon
            a1.timezone = tz
            a1.center_source = source

        # Assign human-friendly, stable unique IDs.
        for city in temp_cities:
            base = f"{city.country_code.lower()}-{slugify(city.ascii_name)}"
            count = self._loc_id_seen.get(base, 0)
            self._loc_id_seen[base] = count + 1
            city.location_id = base if count == 0 else f"{base}-{city.geoname_id}"

        self.cities = temp_cities
        self._raw_alternates = raw_alternates

    # ── indexes ──────────────────────────────────────────────────────────────
    def _add_alias(self, norm: str, kind: str, idx: int) -> None:
        if not norm or len(norm) < 3 and kind != "country":
            return
        bucket = self.place_index[norm]
        ref = (kind, idx)
        if ref not in bucket:
            bucket.append(ref)

    def _build_indexes(self) -> None:
        # Countries
        code_to_idx = {c["code"]: i for i, c in enumerate(load_countries())}
        self._country_codes = list(code_to_idx.keys())
        for alias, codes in self.country_aliases.items():
            for code in codes:
                self._add_alias(alias, "country", code_to_idx[code])
        # Admin-1 regions (ASCII + accents + common "Region of X" forms)
        self._admin_keys = sorted(self.admin1.keys())
        admin_by_key = self.admin1
        for i, key in enumerate(self._admin_keys):
            a1 = admin_by_key[key]
            for raw in (a1.name, a1.ascii_name):
                norm = normalize_match(raw)
                if len(norm) >= 4 and len(norm.split()) <= 7:
                    self._add_alias(norm, "region", i)
            # "Casablanca-Settat" -> also match "Casablanca Settat" (normalisation already strips dash)
        # Cities: primary name/ascii first, then alternate names already collected
        # during the single GeoNames pass.
        raw_alts = getattr(self, "_raw_alternates", {})
        for i, city in enumerate(self.cities):
            primary: list[str] = []
            for raw in (city.name, city.ascii_name):
                norm = normalize_match(raw)
                if norm and (len(norm) >= 3 or len(norm.split()) > 1):
                    if norm not in primary:
                        primary.append(norm)
                    self._add_alias(norm, "city", i)
            city.primary_aliases = tuple(primary)
            existing = set(primary)
            added: list[str] = []
            alternates = raw_alts.get(city.geoname_id) or []
            ordered = sorted(alternates, key=lambda a: (0 if ARABIC_RE.search(a) else 1, len(a)))
            for raw in ordered:
                if len(added) >= 26:
                    break
                norm = normalize_match(raw)
                if not norm or norm in existing:
                    continue
                if norm in _STOPWORDS:
                    continue
                tokens = norm.split()
                if len(tokens) > 6:
                    continue
                if len(tokens) == 1 and len(norm) < 4:
                    # Arabic place names are compact (غزة → غزه, 3 letters); allow them
                    # once common-word collisions have been filtered by _STOPWORDS.
                    if not (len(norm) >= 3 and ARABIC_RE.search(norm) and norm not in _STOPWORDS):
                        continue
                existing.add(norm)
                added.append(norm)
                self._add_alias(norm, "city", i)
                # Arabic definite-article variants: خرطوم ↔ الخرطوم, قاهرة ↔ القاهرة.
                if ARABIC_RE.search(norm) and len(norm) >= 5:
                    if norm.startswith("ال") and len(norm) >= 6:
                        alt = norm[2:]
                    elif not norm.startswith("ال"):
                        alt = "ال" + norm
                    else:
                        alt = ""
                    if alt and len(alt) >= 4 and alt not in existing and alt not in _STOPWORDS:
                        existing.add(alt)
                        added.append(alt)
                        self._add_alias(alt, "city", i)
            city.aliases = tuple(list(primary) + added)

    def _read_alternate_names(self) -> dict[int, list[str]]:
        geo_dir = DATA_DIR / "geonames"
        out: dict[int, list[str]] = {}
        zip_path = geo_dir / "cities15000.zip"
        txt_path = geo_dir / "cities15000.txt"
        lines_iter: Iterator[str]
        if zip_path.exists():
            zf = zipfile.ZipFile(zip_path)
            fh = zf.open("cities15000.txt")
            lines_iter = io.TextIOWrapper(fh, encoding="utf-8", errors="ignore")
        elif txt_path.exists():
            lines_iter = iter(txt_path.read_text(encoding="utf-8", errors="ignore").splitlines())
        else:
            return out
        for line in lines_iter:
            parts = line.rstrip("\n").split("\t")
            if len(parts) < 4 or not parts[3]:
                continue
            try:
                gid = int(parts[0])
            except ValueError:
                continue
            alts = [a.strip() for a in parts[3].split(",") if a.strip()]
            if alts:
                out[gid] = alts
        return out

    # ── lookups ──────────────────────────────────────────────────────────────
    @staticmethod
    def _token_variants(token: str) -> list[str]:
        variants = [token]
        variants.extend(arabic_prefix_variants(token))
        # Deduplicate preserving order.
        return list(dict.fromkeys(variants))

    def iter_place_hits(self, text: str) -> Iterator[tuple[str, list[tuple[str, int]], int, int]]:
        """Yield (alias, refs, start_token, end_token) for place-name n-grams in text."""
        tokens = normalize_match(text).split()
        if not tokens:
            return
        n_tok = len(tokens)
        # Precompute variants per token.
        variants = [self._token_variants(t) for t in tokens]
        for start in range(n_tok):
            seqs: list[tuple[list[str], int]] = [([variants[start][0]], start + 1)]
            # additional initial variants
            for v in variants[start][1:]:
                seqs.append(([v], start + 1))
            for end in range(start, min(n_tok, start + MAX_ALIAS_TOKENS)):
                if end > start:
                    next_vars = variants[end]
                    extended: list[tuple[list[str], int]] = []
                    for seq, _ in seqs:
                        for v in next_vars[:2]:
                            extended.append((seq + [v], end + 1))
                    seqs = extended[:10]
                for seq, end_idx in seqs:
                    alias = " ".join(seq)
                    refs = self.place_index.get(alias)
                    if refs:
                        yield alias, refs, start, end_idx

    def match_city_mentions(self, title: str, body: str = "") -> dict[int, CityHit]:
        """Find all city candidates mentioned in title/body (used by extractor & parser)."""
        hits: dict[int, CityHit] = {}
        for field_name, text, title_bonus in (("title", title or "", True), ("body", body or "", False)):
            if not text:
                continue
            for alias, refs, start, _end in self.iter_place_hits(text):
                for kind, idx in refs:
                    if kind != "city":
                        continue
                    prev = hits.get(idx)
                    if prev:
                        prev.hits += 1
                        prev.in_title = prev.in_title or title_bonus
                        prev.first_pos = min(prev.first_pos, start)
                    else:
                        hits[idx] = CityHit(city_index=idx, alias=alias, hits=1, first_pos=start, in_title=title_bonus)
        return hits

    def match_country_mentions(self, title: str, body: str = "") -> dict[str, dict[str, Any]]:
        """Return country_code -> {hits, in_title, first_pos, aliases} from explicit text mentions."""
        out: dict[str, dict[str, Any]] = {}
        for field_name, text, title_bonus in (("title", title or "", True), ("body", body or "", False)):
            if not text:
                continue
            for alias, refs, start, _end in self.iter_place_hits(text):
                for kind, idx in refs:
                    if kind != "country":
                        continue
                    code = self._country_codes[idx]
                    entry = out.setdefault(code, {"code": code, "hits": 0, "in_title": False, "first_pos": start, "aliases": set(), "score": 0.0})
                    entry["hits"] += 1
                    entry["in_title"] = entry["in_title"] or title_bonus
                    entry["first_pos"] = min(entry["first_pos"], start)
                    entry["aliases"].add(alias)
        return out

    def match_region_mentions(self, title: str, body: str = "") -> dict[int, dict[str, Any]]:
        out: dict[int, dict[str, Any]] = {}
        for field_name, text, title_bonus in (("title", title or "", True), ("body", body or "", False)):
            if not text:
                continue
            for alias, refs, start, _end in self.iter_place_hits(text):
                for kind, idx in refs:
                    if kind != "region":
                        continue
                    a1 = self.admin1[self._admin_keys[idx]]
                    if a1.latitude == 0.0 and a1.longitude == 0.0:
                        continue
                    entry = out.setdefault(idx, {"admin1": a1, "hits": 0, "in_title": False, "first_pos": start, "aliases": set()})
                    entry["hits"] += 1
                    entry["in_title"] = entry["in_title"] or title_bonus
                    entry["first_pos"] = min(entry["first_pos"], start)
                    entry["aliases"].add(alias)
        return out

    def city_is_soft_blocked(self, city: City, alias: str, raw_text: str, query_country: str | None, explicit_country: str | None) -> bool:
        # Country / continent names always resolve at country or region level, not as
        # homonymous cities (e.g. "Africa" is not Mahdia, Tunisia; "Kuwait" is not a city pin).
        if alias in self._hard_blocked:
            return True
        if alias not in SOFT_BLOCKED_PLACE_ALIASES:
            return False
        raw = raw_text or ""
        # Ambiguous common-word city names only resolve when clearly used as a proper
        # noun in the original text ("Sale"/"Salé", "Alexandria", "Nice"), and anchored
        # by a locative phrase or matching country context.
        proper_forms: list[str] = []
        for form in {city.name, city.ascii_name}:
            if form and len(form) >= 3 and re.search(rf"(?<!\w){re.escape(form)}(?!\w)", raw):
                proper_forms.append(form)
        title_case = " ".join(w[:1].upper() + w[1:] for w in alias.split())
        if re.search(rf"(?<!\w){re.escape(title_case)}(?!\w)", raw):
            proper_forms.append(title_case)
        if proper_forms:
            anchored = bool(explicit_country and explicit_country == city.country_code)
            if not anchored:
                for form in proper_forms:
                    if re.search(
                        rf"(?i)(?:\b(?:in|at|near|from|to|outside|inside|around|across|visit(?:s|ed|ing)?|arriv(?:e|ed|es|ing)|leave|left)\s+(?:the\s+)?){re.escape(form)}(?!\w)",
                        raw,
                    ):
                        anchored = True
                        break
            if anchored:
                return False
            # A capitalised collision at the very start of a title ("Sale of the century")
            # or bare non-locative mention is still ambiguous.
            return True
        # All-caps headlines ("SALE ...") are unambiguous only with country anchoring.
        if raw.isupper() and query_country and query_country == city.country_code:
            return False
        return True

    def capital_or_country_marker(self, country_code: str) -> City | None:
        """Return the largest city for a country (used only for suggestions, never auto-pins)."""
        candidates = [c for c in self.cities if c.country_code == country_code]
        return max(candidates, key=lambda c: c.population) if candidates else None

    def major_cities(self, country_code: str, limit: int = 10) -> list[dict[str, Any]]:
        cities = sorted(
            [c for c in self.cities if c.country_code == country_code],
            key=lambda c: (-c.capital_rank, -c.population),
        )
        # Prefer population ranking but make sure the capital appears.
        capitals = [c for c in cities if c.feature_code in ("PPLC", "PPLA")][:2]
        rest = sorted(cities, key=lambda c: -c.population)
        out: list[City] = []
        for c in capitals + rest:
            if c not in out:
                out.append(c)
            if len(out) >= limit:
                break
        return [city_to_location(c) for c in out]


def city_to_location(city: City, *, evidence: dict[str, Any] | None = None, confidence: float = 0.6,
                     source: str = "gazetteer:geonames") -> dict[str, Any]:
    precision = "district" if city.feature_code == "PPLX" else "city"
    return {
        "id": city.location_id,
        "name": city.name,
        "admin1": city.admin1_name,
        "country_code": city.country_code,
        "latitude": round(city.latitude, 5),
        "longitude": round(city.longitude, 5),
        "precision": precision,
        "confidence": round(float(confidence), 2),
        "timezone": city.timezone,
        "geoname_id": city.geoname_id,
        "population": city.population,
        "source": source,
        "evidence": evidence or {},
    }


def admin1_to_location(a1: Admin1, confidence: float = 0.6, evidence: dict[str, Any] | None = None) -> dict[str, Any] | None:
    if not a1.latitude and not a1.longitude:
        return None
    return {
        "id": a1.location_id,
        "name": a1.name,
        "admin1": a1.name,
        "country_code": a1.country_code,
        "latitude": round(a1.latitude, 5),
        "longitude": round(a1.longitude, 5),
        "precision": "region",
        "confidence": round(float(confidence), 2),
        "timezone": a1.timezone or (get_country(a1.country_code) or {}).get("timezone"),
        "geoname_id": a1.geoname_id,
        "population": None,
        "source": "gazetteer:admin1_reference",
        "evidence": evidence or {},
        "reference_note": "Reference point is the region's administrative capital / largest city, not an exact event coordinate.",
    }


def country_marker_location(country_code: str, *, confidence: float = 0.58, source: str = "gazetteer:country_centroid",
                            evidence: dict[str, Any] | None = None) -> dict[str, Any] | None:
    c = get_country(country_code)
    if not c:
        return None
    lon, lat = c["centroid"]
    return {
        "id": f"country-{country_code.lower()}",
        "name": c["name"],
        "admin1": None,
        "country_code": country_code,
        "latitude": round(float(lat), 5),
        "longitude": round(float(lon), 5),
        "precision": "country",
        "confidence": round(float(confidence), 2),
        "timezone": c.get("timezone"),
        "geoname_id": None,
        "population": c.get("population"),
        "source": source,
        "evidence": evidence or {},
        "reference_note": "Country-level marker uses the Natural Earth label point (country centroid), never the capital by default.",
    }


@lru_cache(maxsize=1)
def get_gazetteer() -> Gazetteer:
    return Gazetteer()
