"""Build ATLAS PULSE static geo assets from upstream open datasets.

Usage:
    backend/.venv/Scripts/python.exe scripts/build_assets.py

Inputs (downloaded automatically to .cache/assets if missing):
  * mledoze/countries (ODbL)            -> backend/app/data/countries.json
  * Natural Earth 1:50m admin-0 (public domain)
                                         -> frontend/public/geo/world-countries.geo.json
  * Natural Earth graticule              -> frontend/public/geo/graticule.geo.json
  * GeoNames cities15000 + admin1 codes (CC BY 4.0)
                                         -> backend/app/data/geonames/
"""
from __future__ import annotations

import io
import json
import math
import shutil
import time
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CACHE = ROOT / ".cache" / "assets"
BACKEND_DATA = ROOT / "backend" / "app" / "data"
FRONTEND_GEO = ROOT / "frontend" / "public" / "geo"

SOURCES = {
    "countries_raw.json": "https://raw.githubusercontent.com/mledoze/countries/master/countries.json",
    "ne_50m_countries.geojson": "https://raw.githubusercontent.com/nvkelso/natural-earth-vector/master/geojson/ne_50m_admin_0_countries.geojson",
    "cities15000.zip": "https://download.geonames.org/export/dump/cities15000.zip",
    "admin1CodesASCII.txt": "https://download.geonames.org/export/dump/admin1CodesASCII.txt",
}

# Countries commonly grouped under the Middle East in newsrooms.
MIDDLE_EAST = {
    "BH", "EG", "IR", "IQ", "IL", "JO", "KW", "LB", "OM", "PS", "QA", "SA", "SY", "TR", "AE", "YE",
}

MACRO_REGION = {
    "Africa": "Africa",
    "Europe": "Europe",
    "Asia": "Asia",
    "Oceania": "Oceania",
    "Antarctica": "Antarctica",
}

# Hand-curated aliases (normalised at parse time) for ambiguous / colloquial names.
EXTRA_ALIASES: dict[str, list[str]] = {
    "US": ["US", "USA", "U.S.", "U.S.A.", "United States", "America", "États-Unis", "Etats-Unis", "أمريكا", "الولايات المتحدة", "الولايات المتحدة الأمريكية"],
    "GB": ["UK", "U.K.", "Britain", "Great Britain", "Royaume-Uni", "Angleterre", "بريطانيا", "المملكة المتحدة", "إنجلترا"],
    "AE": ["UAE", "U.A.E.", "Emirates", "Émirats arabes unis", "Emirats arabes unis", "الإمارات", "دولة الإمارات"],
    "SA": ["KSA", "Kingdom of Saudi Arabia", "Saudi", "Arabie saoudite", "السعودية", "المملكة العربية السعودية"],
    "EG": ["Egypt", "Égypte", "Egypte", "مصر"],
    "MA": ["Morocco", "Maroc", "Royaume du Maroc", "المغرب", "المملكة المغربية", "مغرب"],
    "DZ": ["Algeria", "Algérie", "Algerie", "الجزائر"],
    "TN": ["Tunisia", "Tunisie", "تونس"],
    "LY": ["Libya", "Libye", "ليبيا"],
    "MR": ["Mauritania", "Mauritanie", "موريتانيا"],
    "SD": ["Sudan", "Soudan", "السودان"],
    "SS": ["South Sudan", "Soudan du Sud", "جنوب السودان"],
    "CD": ["DR Congo", "DRC", "Congo-Kinshasa", "RD Congo", "RDC", "Democratic Republic of the Congo", "République démocratique du Congo", "الكونغو الديمقراطية"],
    "CG": ["Congo-Brazzaville", "Republic of the Congo", "Congo", "الكونغو"],
    "CI": ["Ivory Coast", "Côte d'Ivoire", "Cote d'Ivoire", "ساحل العاج"],
    "CZ": ["Czechia", "Czech Republic", "Tchéquie", "République tchèque", "التشيك"],
    "NL": ["Holland", "Netherlands", "Pays-Bas", "Hollande", "هولندا"],
    "MM": ["Burma", "Myanmar", "Birmanie", "ميانمار"],
    "KR": ["South Korea", "Republic of Korea", "Corée du Sud", "كوريا الجنوبية"],
    "KP": ["North Korea", "Corée du Nord", "كوريا الشمالية"],
    "RU": ["Russia", "Russian Federation", "Russie", "روسيا"],
    "TR": ["Turkey", "Türkiye", "Turquie", "تركيا"],
    "IR": ["Iran", "Islamic Republic of Iran", "Iran", "إيران"],
    "SY": ["Syria", "Syrie", "سوريا"],
    "PS": ["Palestine", "Palestinian territories", "Palestinian territories", "Palestine", "فلسطين", "الأراضي الفلسطينية"],
    "IL": ["Israel", "Israël", "إسرائيل"],
    "LB": ["Lebanon", "Liban", "لبنان"],
    "JO": ["Jordan", "Jordanie", "الأردن"],
    "IQ": ["Iraq", "Irak", "العراق"],
    "YE": ["Yemen", "Yémen", "اليمن"],
    "QA": ["Qatar", "Qatar", "قطر"],
    "KW": ["Kuwait", "Koweït", "Koweit", "الكويت"],
    "BH": ["Bahrain", "Bahreïn", "البحرين"],
    "OM": ["Oman", "Oman", "عمان", "سلطنة عمان"],
    "AF": ["Afghanistan", "Afghanistan", "أفغانستان"],
    "UA": ["Ukraine", "Ukraine", "أوكرانيا"],
    "BY": ["Belarus", "Biélorussie", "Bélarus", "بيلاروسيا"],
    "TW": ["Taiwan", "Taïwan", "تايوان"],
    "VN": ["Vietnam", "Viet Nam", "Viêt Nam", "فيتنام"],
    "LA": ["Laos", "Lao PDR", "Laos", "لاوس"],
    "BO": ["Bolivia", "Bolivie", "بوليفيا"],
    "VE": ["Venezuela", "Venezuela", "فنزويلا"],
    "TZ": ["Tanzania", "Tanzanie", "تنزانيا"],
    "MD": ["Moldova", "Moldavie", "مولدوفا"],
    "MK": ["North Macedonia", "Macédoine du Nord", "مقدونيا الشمالية"],
    "SZ": ["Eswatini", "Swaziland", "إسواتيني"],
    "TL": ["Timor-Leste", "East Timor", "Timor oriental", "تيمور الشرقية"],
    "VA": ["Vatican", "Vatican City", "Saint-Siège", "الفاتيكان"],
    "BN": ["Brunei", "Brunei Darussalam", "Brunei", "بروناي"],
    "CV": ["Cape Verde", "Cabo Verde", "Cap-Vert", "الرأس الأخضر"],
    "FM": ["Micronesia", "Micronesia", "Micronésie", "ميكرونيزيا"],
    "WS": ["Samoa", "Samoa", "ساموا"],
    "ST": ["São Tomé and Príncipe", "Sao Tome and Principe", "Sao Tomé-et-Principe", "ساو تومي وبرينسيبي"],
    "XK": ["Kosovo", "Kosovo", "كوسوفو"],
    "EH": ["Western Sahara", "Sahara occidental", "الصحراء الغربية"],
    "HK": ["Hong Kong", "Hong Kong", "هونغ كونغ"],
    "MO": ["Macau", "Macao", "ماكاو"],
}

# Countries whose capital/hq timezone is more accurately stated explicitly than
# derived from a single border-adjacent coordinate.
TZ_OVERRIDES = {
    "US": "America/New_York", "CA": "America/Toronto", "MX": "America/Mexico_City",
    "BR": "America/Sao_Paulo", "AR": "America/Argentina/Buenos_Aires", "CL": "America/Santiago",
    "RU": "Europe/Moscow", "CN": "Asia/Shanghai", "IN": "Asia/Kolkata", "ID": "Asia/Jakarta",
    "AU": "Australia/Sydney", "IL": "Asia/Jerusalem", "PS": "Asia/Hebron", "KZ": "Asia/Almaty",
    "ES": "Europe/Madrid", "PT": "Europe/Lisbon", "FR": "Europe/Paris", "GB": "Europe/London",
    "MA": "Africa/Casablanca", "DZ": "Africa/Algiers", "TN": "Africa/Tunis", "LY": "Africa/Tripoli",
    "EG": "Africa/Cairo", "TR": "Europe/Istanbul", "IR": "Asia/Tehran", "SA": "Asia/Riyadh",
    "AE": "Asia/Dubai", "QA": "Asia/Qatar", "PK": "Asia/Karachi", "BD": "Asia/Dhaka",
    "NG": "Africa/Lagos", "ZA": "Africa/Johannesburg", "KE": "Africa/Nairobi", "ET": "Africa/Addis_Ababa",
    "KW": "Asia/Kuwait", "BH": "Asia/Bahrain", "OM": "Asia/Muscat", "JO": "Asia/Amman", "LB": "Asia/Beirut",
    "SY": "Asia/Damascus", "IQ": "Asia/Baghdad", "YE": "Asia/Aden", "SD": "Africa/Khartoum",
    "MR": "Africa/Nouakchott", "SO": "Africa/Mogadishu", "DJ": "Africa/Djibouti", "ER": "Africa/Asmara",
    "SS": "Africa/Juba", "ML": "Africa/Bamako", "NE": "Africa/Niamey", "TD": "Africa/Ndjamena",
    "BF": "Africa/Ouagadougou", "SN": "Africa/Dakar", "CI": "Africa/Abidjan", "GH": "Africa/Accra",
    "CM": "Africa/Douala", "CD": "Africa/Kinshasa", "CG": "Africa/Brazzaville", "GA": "Africa/Libreville",
    "CF": "Africa/Bangui", "BI": "Africa/Bujumbura", "RW": "Africa/Kigali", "UG": "Africa/Kampala",
    "TZ": "Africa/Dar_es_Salaam", "ZW": "Africa/Harare", "ZM": "Africa/Lusaka", "MW": "Africa/Blantyre",
    "MZ": "Africa/Maputo", "BW": "Africa/Gaborone", "NA": "Africa/Windhoek", "AO": "Africa/Luanda",
    "MG": "Indian/Antananarivo", "MU": "Indian/Mauritius", "LY": "Africa/Tripoli", "TN": "Africa/Tunis",
}

# Small territories / dependencies that clutter the search registry but are still selectable.
FLAG_BASE = 0x1F1E6


def fetch(name: str, url: str) -> Path:
    CACHE.mkdir(parents=True, exist_ok=True)
    target = CACHE / name
    # Allow reusing a pre-downloaded file from a local path given via ATLAS_ASSET_CACHE.
    local = Path(__file__).resolve().parents[1] / ".cache" / "assets" / name
    if not target.exists() or target.stat().st_size < 1000:
        print(f"  downloading {name} ...", flush=True)
        req = urllib.request.Request(url, headers={"User-Agent": "AtlasPulseAssetBuilder/1.0"})
        with urllib.request.urlopen(req, timeout=90) as resp, open(target, "wb") as fh:
            shutil.copyfileobj(resp, fh)
    return target


def flag_emoji(cc: str) -> str:
    try:
        return "".join(chr(FLAG_BASE + ord(ch) - 65) for ch in cc.upper() if "A" <= ch <= "Z")
    except Exception:
        return ""


def macro_region(cc: str, region: str, subregion: str) -> str:
    if cc in MIDDLE_EAST:
        return "Middle East"
    if region == "Americas":
        return "South America" if "South America" in subregion else "North America"
    return MACRO_REGION.get(region, "Other")


def round_coords(obj, ndigits: int = 3):
    if isinstance(obj, float):
        return round(obj, ndigits)
    if isinstance(obj, list):
        return [round_coords(x, ndigits) for x in obj]
    return obj


def build_countries():
    from timezonefinder import TimezoneFinder

    tf = TimezoneFinder()
    raw = json.loads(fetch("countries_raw.json", SOURCES["countries_raw.json"]).read_text(encoding="utf-8"))
    ne = json.loads(fetch("ne_50m_countries.geojson", SOURCES["ne_50m_countries.geojson"]).read_text(encoding="utf-8"))

    ne_by_a3: dict[str, dict] = {}
    for feat in ne["features"]:
        p = feat["properties"]
        for key in ("ADM0_A3", "ISO_A3", "ISO_A3_EH", "SU_A3"):
            if p.get(key) and p[key] != "-99":
                ne_by_a3.setdefault(p[key], p)

    countries: list[dict] = []
    a3_to_cc: dict[str, str] = {}
    for c in raw:
        cc = c.get("cca2", "")
        if not cc or len(cc) != 2 or not cc.isalpha():
            continue
        # Skip uninhabited Antarctic dependencies from the interactive registry.
        if cc in {"AQ", "BV", "HM", "TF", "UM"}:
            continue
        latlng = c.get("latlng") or [0, 0]
        capital_info = (c.get("capitalInfo") or {}).get("latlng") or latlng
        tz = TZ_OVERRIDES.get(cc)
        if not tz:
            try:
                tz = tf.timezone_at(lng=float(capital_info[1]), lat=float(capital_info[0]))
                if not tz:
                    tz = tf.timezone_at(lng=float(latlng[1]), lat=float(latlng[0]))
            except Exception:
                tz = None
        ne_p = ne_by_a3.get(c.get("cca3", ""), {})
        centroid = [ne_p.get("LABEL_X"), ne_p.get("LABEL_Y")]
        if centroid[0] is None or centroid[1] is None:
            centroid = [latlng[1], latlng[0]]
        trans_raw = (c.get("name") or {}).get("translations") or {}
        translations = {}
        for lang in ("ara", "fra", "eng", "spa", "por", "deu", "ita", "nld", "rus", "tur", "zho", "jpn", "kor", "hin", "heb", "fas", "urd", "swa"):
            entry = trans_raw.get(lang)
            if entry and entry.get("common"):
                translations[lang] = entry["common"]
        if ne_p.get("NAME_AR"):
            translations.setdefault("ara", ne_p["NAME_AR"])
        if ne_p.get("NAME_FR"):
            translations.setdefault("fra", ne_p["NAME_FR"])
        languages = c.get("languages") or {}
        lang_names = list(languages.values())
        lang_codes = list(languages.keys())
        primary_lang = lang_codes[0] if lang_codes else "en"
        # News languages: official languages plus English/French/Arabic where widely used.
        news_languages = list(dict.fromkeys(lang_codes[:4] + ["en", "fr", "ar"]))[:5]
        region = c.get("region") or "Other"
        subregion = c.get("subregion") or ""
        entry = {
            "code": cc,
            "cca3": c.get("cca3") or "",
            "ccn3": c.get("ccn3") or "",
            "name": (c.get("name") or {}).get("common") or cc,
            "official_name": (c.get("name") or {}).get("official") or "",
            "native_name": ((c.get("name") or {}).get("native") or {}).get(primary_lang, {}).get("common", ""),
            "translations": translations,
            "capital": (c.get("capital") or [""])[0],
            "capital_latlng": [round(float(x), 5) for x in capital_info],
            "latlng": [round(float(latlng[1]), 5), round(float(latlng[0]), 5)],  # [lng, lat]
            "centroid": [round(float(centroid[0]), 5), round(float(centroid[1]), 5)],
            "region": region,
            "subregion": subregion,
            "macro_region": macro_region(cc, region, subregion),
            "population": c.get("population") or 0,
            "area": c.get("area") or 0,
            "languages": lang_names,
            "language_codes": lang_codes,
            "primary_language": primary_lang,
            "news_languages": news_languages,
            "currency": list((c.get("currencies") or {}).keys())[:1],
            "timezone": tz or "UTC",
            "flag": (c.get("flag") if isinstance(c.get("flag"), str) else "") or flag_emoji(cc),
            "borders": c.get("borders") or [],
            "aliases": [],
            "ne_iso3": ne_p.get("ADM0_A3") or c.get("cca3") or "",
        }
        countries.append(entry)
        a3_to_cc[entry["cca3"]] = cc

    by_code = {c["code"]: c for c in countries}
    for c in countries:
        c["borders"] = [a3_to_cc[b] for b in c["borders"] if b in a3_to_cc]
        aliases = []
        for value in [c["name"], c["official_name"], c["native_name"], c["translations"].get("eng", ""), c["translations"].get("fra", ""), c["translations"].get("ara", ""), c.get("ne_iso3", "")]:
            if value:
                aliases.append(value)
        aliases.extend(EXTRA_ALIASES.get(c["code"], []))
        c["aliases"] = list(dict.fromkeys([a.strip() for a in aliases if a and a.strip()]))

    # Keep alias list complete for manual overrides of codes that were skipped (e.g. XK).
    countries.sort(key=lambda x: x["name"])
    BACKEND_DATA.mkdir(parents=True, exist_ok=True)
    out = BACKEND_DATA / "countries.json"
    out.write_text(json.dumps(countries, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"  countries.json: {len(countries)} countries, {out.stat().st_size // 1024} KB")
    return countries, ne


def build_world_geojson(countries: list[dict], ne: dict):
    by_a3 = {c["cca3"]: c["code"] for c in countries}
    by_code = {c["code"]: c for c in countries}
    seen: dict[str, dict] = {}
    special = {"SOL": "SO", "CYN": "CY", "KAS": "IN"}
    unmapped = []
    for feat in ne["features"]:
        p = feat["properties"]
        cc = None
        iso2 = p.get("ISO_A2_EH") or p.get("ISO_A2")
        if iso2 and iso2 != "-99" and iso2 in by_code:
            cc = iso2
        if not cc:
            for key in ("ADM0_A3", "ISO_A3_EH", "ISO_A3", "SU_A3"):
                val = p.get(key)
                if val and val in special:
                    cc = special[val]
                    break
                if val and val in by_a3:
                    cc = by_a3[val]
                    break
        if not cc:
            unmapped.append((p.get("ADMIN"), p.get("ISO_A2_EH"), p.get("ADM0_A3")))
            continue
        # Territories that Natural Earth folds into a sovereign polygon get their own
        # feature only if they exist separately; otherwise they keep the sovereign code.
        c = by_code.get(cc, {})
        props = {
            "id": cc,
            "name": c.get("name") or p.get("ADMIN"),
            "name_fr": (c.get("translations") or {}).get("fra") or p.get("NAME_FR"),
            "name_ar": (c.get("translations") or {}).get("ara") or p.get("NAME_AR"),
            "name_native": c.get("native_name") or p.get("NAME"),
            "iso3": c.get("cca3") or p.get("ADM0_A3"),
            "continent": p.get("CONTINENT"),
            "subregion": p.get("SUBREGION"),
            "macro_region": c.get("macro_region"),
        }
        geom = feat["geometry"]
        rounded = {"type": geom["type"], "coordinates": round_coords(geom["coordinates"], 3)}
        if cc in seen:
            # Merge multi-feature countries into one MultiPolygon for a unique feature id.
            existing = seen[cc]
            eg = existing["geometry"]
            polys = []
            for g in (eg, rounded):
                if g["type"] == "Polygon":
                    polys.append(g["coordinates"])
                elif g["type"] == "MultiPolygon":
                    polys.extend(g["coordinates"])
            eg["type"] = "MultiPolygon"
            eg["coordinates"] = polys
        else:
            feat_out = {"type": "Feature", "id": cc, "properties": props, "geometry": rounded}
            seen[cc] = feat_out
    # Approximate area (km^2) used as a label collision priority on the globe.
    def _ring_area(ring):
        total = 0.0
        for i in range(len(ring) - 1):
            x1, y1 = ring[i][0], ring[i][1]
            x2, y2 = ring[i + 1][0], ring[i + 1][1]
            total += x1 * y2 - x2 * y1
        return abs(total) / 2.0

    def _feature_area(geom):
        g = geom["type"]
        polys = [geom["coordinates"]] if g == "Polygon" else geom["coordinates"] if g == "MultiPolygon" else []
        area = 0.0
        for poly in polys:
            if not poly:
                continue
            ring = poly[0]
            m = len(ring) - 1 if len(ring) > 1 and ring[0] == ring[-1] else len(ring)
            if m <= 0:
                continue
            mean_lat = sum(pt[1] for pt in ring[:m]) / m
            area += _ring_area(ring[: m + 1] if m == len(ring) else ring) * 111.32 * 111.32 * math.cos(math.radians(mean_lat))
        return max(1.0, area)

    for feat in seen.values():
        feat["properties"]["_area"] = int(_feature_area(feat["geometry"]))

    fc = {"type": "FeatureCollection", "features": list(seen.values())}
    FRONTEND_GEO.mkdir(parents=True, exist_ok=True)
    out = FRONTEND_GEO / "world-countries.geo.json"
    out.write_text(json.dumps(fc, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"  world-countries.geo.json: {len(fc['features'])} features, {out.stat().st_size // 1024} KB")
    if unmapped:
        print("  unmapped NE features:", unmapped[:12], "... total", len(unmapped))
    # Report registry codes without geometry.
    missing = [c["code"] for c in countries if c["code"] not in seen]
    print(f"  registry codes without NE polygon: {missing}")


def build_graticule():
    features = []
    for lon in range(-180, 180, 15):
        coords = [[lon, lat] for lat in range(-80, 85, 5)]
        features.append({"type": "Feature", "properties": {"kind": "meridian", "value": lon}, "geometry": {"type": "LineString", "coordinates": coords}})
    for lat in range(-75, 76, 15):
        coords = [[lon, lat] for lon in range(-180, 181, 5)]
        features.append({"type": "Feature", "properties": {"kind": "parallel", "value": lat}, "geometry": {"type": "LineString", "coordinates": coords}})
    fc = {"type": "FeatureCollection", "features": features}
    out = FRONTEND_GEO / "graticule.geo.json"
    out.write_text(json.dumps(fc, separators=(",", ":")), encoding="utf-8")
    print(f"  graticule.geo.json: {len(features)} lines, {out.stat().st_size // 1024} KB")


def build_geonames():
    dest = BACKEND_DATA / "geonames"
    dest.mkdir(parents=True, exist_ok=True)
    for key in ("cities15000.zip", "admin1CodesASCII.txt"):
        src = fetch(key, SOURCES[key])
        shutil.copyfile(src, dest / key)
    print("  geonames copied:", [p.name for p in dest.iterdir()])


def main():
    started = time.time()
    print("Building ATLAS PULSE geo assets...")
    countries, ne = build_countries()
    build_world_geojson(countries, ne)
    build_graticule()
    build_geonames()
    print(f"Done in {time.time() - started:.1f}s")


if __name__ == "__main__":
    main()
