"""Reference registries: regions, news categories and country helpers."""
from __future__ import annotations

import json
from functools import lru_cache
from typing import Any

from ..config import DATA_DIR
from ..text import normalize_match

# Middle East countries (shared with the asset builder).
MIDDLE_EAST = {"BH", "EG", "IR", "IQ", "IL", "JO", "KW", "LB", "OM", "PS", "QA", "SA", "SY", "TR", "AE", "YE"}
GULF = {"SA", "AE", "QA", "KW", "BH", "OM"}
LEVANT = {"SY", "LB", "JO", "IL", "PS"}
MAGHREB = {"MA", "DZ", "TN", "LY", "MR"}
SAHEL = {"ML", "BF", "NE", "TD", "SD"}
HORN = {"ET", "SO", "ER", "DJ", "SD", "SS", "KE"}
LATAM_EXTRA = {"MX", "GT", "BZ", "SV", "HN", "NI", "CR", "PA", "CU", "DO", "HT", "JM", "TT", "BS", "BB", "PR", "HT"}


@lru_cache
def load_countries() -> list[dict[str, Any]]:
    raw = json.loads((DATA_DIR / "countries.json").read_text(encoding="utf-8"))
    return raw


@lru_cache
def countries_by_code() -> dict[str, dict[str, Any]]:
    return {c["code"]: c for c in load_countries()}


def get_country(code: str | None) -> dict[str, Any] | None:
    if not code:
        return None
    return countries_by_code().get(code.upper())


def country_brief(c: dict[str, Any]) -> dict[str, Any]:
    """Compact country shape returned by the API."""
    return {
        "code": c["code"],
        "name": c["name"],
        "official_name": c.get("official_name"),
        "translations": {k: c["translations"].get(k) for k in ("ara", "fra", "eng") if c.get("translations", {}).get(k)},
        "capital": c.get("capital"),
        "centroid": c.get("centroid"),
        "latlng": c.get("latlng"),
        "region": c.get("region"),
        "subregion": c.get("subregion"),
        "macro_region": c.get("macro_region"),
        "timezone": c.get("timezone"),
        "flag": c.get("flag"),
        "languages": c.get("languages") or [],
        "language_codes": c.get("language_codes") or [],
        "news_languages": c.get("news_languages") or [],
        "population": c.get("population") or 0,
        "area": c.get("area") or 0,
        "borders": c.get("borders") or [],
    }


REGION_DEFS: list[dict[str, Any]] = [
    {
        "key": "global", "name": "Global", "aliases": ["global", "world", "worldwide", "around the world", "international", "monde", "international", "العالم", "العالمي", "حول العالم", "دولي"],
        "center": [8.0, 22.0], "zoom": 1.55, "macro": True, "countries": None,
    },
    {
        "key": "africa", "name": "Africa", "aliases": ["africa", "african", "afrique", "africain", "africaine", "أفريقيا", "افريقيا", "القارة الأفريقية", "القارة الافريقية"],
        "center": [19.0, 3.5], "zoom": 2.35, "macro": True, "countries": None,
    },
    {
        "key": "middle-east", "name": "Middle East", "aliases": ["middle east", "mideast", "middle-east", "mena", "moyen-orient", "moyen orient", "proche-orient", "proche orient", "الشرق الأوسط", "الشرق الاوسط", "شرق أوسط", "منطقة الشرق الأوسط"],
        "center": [45.0, 27.5], "zoom": 3.05, "macro": True, "countries": None,
    },
    {
        "key": "europe", "name": "Europe", "aliases": ["europe", "european", "european union", "eu", "europeen", "européen", "européenne", "union européenne", "union europeenne", "أوروبا", "اوروبا", "أوروبي", "الاتحاد الأوروبي"],
        "center": [12.0, 50.0], "zoom": 3.15, "macro": True, "countries": None,
    },
    {
        "key": "asia", "name": "Asia", "aliases": ["asia", "asian", "asie", "asiatique", "آسيا", "اسيا", "آسيوي"],
        "center": [96.0, 33.0], "zoom": 2.65, "macro": True, "countries": None,
    },
    {
        "key": "north-america", "name": "North America", "aliases": ["north america", "north american", "amérique du nord", "amerique du nord", "أمريكا الشمالية", "امريكا الشمالية"],
        "center": [-98.0, 42.0], "zoom": 2.65, "macro": True, "countries": None,
    },
    {
        "key": "south-america", "name": "South America", "aliases": ["south america", "south american", "latin america", "latam", "amérique du sud", "amerique du sud", "amérique latine", "amerique latine", "أمريكا الجنوبية", "امريكا الجنوبية", "أمريكا اللاتينية"],
        "center": [-61.0, -17.0], "zoom": 2.75, "macro": True, "countries": None,
    },
    {
        "key": "oceania", "name": "Oceania", "aliases": ["oceania", "pacific", "south pacific", "australasia", "océanie", "oceanie", "pacificifique", "pacifique", "أوقيانوسيا", "أوقيانيا", "المحيط الهادئ"],
        "center": [146.0, -25.0], "zoom": 3.0, "macro": True, "countries": None,
    },
    # Sub-regions / thematic regions (used when explicitly named).
    {
        "key": "maghreb", "name": "Maghreb", "aliases": ["maghreb", "north africa", "north african", "afrique du nord", "المغرب العربي", "شمال أفريقيا", "شمال افريقيا"],
        "center": [2.5, 31.5], "zoom": 4.25, "macro": False, "codes": sorted(MAGHREB),
    },
    {
        "key": "sahel", "name": "Sahel", "aliases": ["sahel", "الساحل", "منطقة الساحل"],
        "center": [2.0, 14.5], "zoom": 4.0, "macro": False, "codes": sorted(SAHEL),
    },
    {
        "key": "horn-of-africa", "name": "Horn of Africa", "aliases": ["horn of africa", "corne de l'afrique", "corne de l afrique", "القرن الأفريقي", "القرن الافريقي"],
        "center": [44.0, 8.0], "zoom": 4.6, "macro": False, "codes": sorted(HORN),
    },
    {
        "key": "gulf", "name": "Gulf", "aliases": ["gulf", "gcc", "gulf countries", "golfe", "conseil de coopération du golfe", "الخليج", "دول الخليج", "مجلس التعاون الخليجي"],
        "center": [51.0, 25.5], "zoom": 5.0, "macro": False, "codes": sorted(GULF),
    },
    {
        "key": "levant", "name": "Levant", "aliases": ["levant", "الشام", "بلاد الشام", "المشرق العربي"],
        "center": [36.5, 32.5], "zoom": 5.2, "macro": False, "codes": sorted(LEVANT),
    },
    {
        "key": "sub-saharan-africa", "name": "Sub-Saharan Africa", "aliases": ["sub-saharan africa", "sub saharan africa", "afrique subsaharienne", "أفريقيا جنوب الصحراء", "افريقيا جنوب الصحراء"],
        "center": [20.0, -2.0], "zoom": 2.6, "macro": False, "codes": None,
    },
    {
        "key": "southeast-asia", "name": "Southeast Asia", "aliases": ["southeast asia", "south-east asia", "asean", "asie du sud-est", "asie du sud est", "جنوب شرق آسيا", "آسيان"],
        "center": [108.0, 6.0], "zoom": 3.9, "macro": False, "codes": ["ID", "MY", "SG", "TH", "VN", "PH", "KH", "LA", "MM", "BN", "TL"],
    },
    {
        "key": "central-asia", "name": "Central Asia", "aliases": ["central asia", "asie centrale", "آسيا الوسطى", "اسيا الوسطى"],
        "center": [65.0, 42.5], "zoom": 3.8, "macro": False, "codes": ["KZ", "UZ", "TM", "KG", "TJ", "AF"],
    },
    {
        "key": "balkans", "name": "Balkans", "aliases": ["balkans", "western balkans", "balkans occidentaux", "البلقان"],
        "center": [20.0, 43.0], "zoom": 5.0, "macro": False, "codes": ["AL", "BA", "BG", "HR", "GR", "ME", "MK", "RS", "SI", "XK", "RO"],
    },
    {
        "key": "scandinavia", "name": "Scandinavia", "aliases": ["scandinavia", "nordic countries", "nordics", "scandinavie", "pays nordiques", "الدول الاسكندنافية", "إسكندنافيا"],
        "center": [16.0, 62.0], "zoom": 3.5, "macro": False, "codes": ["DK", "FI", "IS", "NO", "SE"],
    },
    {
        "key": "caribbean", "name": "Caribbean", "aliases": ["caribbean", "caraïbes", "caraibes", "الكاريبي", "منطقة البحر الكاريبي"],
        "center": [-73.0, 18.5], "zoom": 5.0, "macro": False, "codes": ["CU", "DO", "HT", "JM", "TT", "BS", "BB", "PR", "DM", "GD", "LC", "VC", "AG", "KN"],
    },
]


def _region_countries(defn: dict[str, Any]) -> list[str]:
    if defn.get("codes"):
        return list(defn["codes"])
    if defn["key"] == "global":
        return [c["code"] for c in load_countries()]
    if defn["key"] == "sub-saharan-africa":
        return [c["code"] for c in load_countries() if c["macro_region"] == "Africa" and c["code"] not in {"MA", "DZ", "TN", "LY", "EG"}] or [
            c["code"] for c in load_countries() if c["macro_region"] == "Africa" and c["code"] not in {"MA", "DZ", "TN", "LY"}
        ]
    codes = [c["code"] for c in load_countries() if c["macro_region"] == defn["name"]]
    # Egypt is transcontinental and sits in both the Africa and Middle East news theatres.
    if defn["key"] == "africa" and "EG" not in codes:
        codes.append("EG")
    return codes


@lru_cache
def regions() -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    for d in REGION_DEFS:
        item = dict(d)
        item["country_codes"] = _region_countries(d)
        out[d["key"]] = item
    return out


def get_region(key: str | None) -> dict[str, Any] | None:
    if not key:
        return None
    return regions().get(key)


def region_for_code(code: str | None) -> dict[str, Any] | None:
    if not code:
        return None
    c = get_country(code)
    if not c:
        return None
    macro = c.get("macro_region")
    mapping = {
        "Africa": "africa", "Middle East": "middle-east", "Europe": "europe", "Asia": "asia",
        "North America": "north-america", "South America": "south-america", "Oceania": "oceania",
    }
    return regions().get(mapping.get(macro, "global"))


# ── Categories ────────────────────────────────────────────────────────────────
CATEGORY_DEFS: list[dict[str, Any]] = [
    {
        "key": "politics", "name": "Politics", "names": {"fr": "Politique", "ar": "سياسة"}, "color": "#43D9FF", "icon": "landmark",
        "keywords": [
            "politics", "political", "election", "elections", "vote", "votes", "voters", "voting", "government", "parliament",
            "president", "prime minister", "minister", "ministers", "cabinet", "party", "coalition", "opposition", "senate",
            "congress", "lawmakers", "mps", "referendum", "constitution", "impeachment", "coup", "policy", "policies",
            "politique", "élection", "élections", "election", "scrutin", "vote", "électeurs", "gouvernement", "parlement",
            "président", "premier ministre", "ministre", "ministres", "parti", "coalition", "opposition", "sénat",
            "assemblée", "députés", "référendum", "constitution", "coup d'état", "politiques publiques",
            "سياسة", "سياسي", "سياسية", "انتخابات", "انتخاب", "تصويت", "ناخبين", "حكومة", "برلمان", "البرلمان",
            "رئيس", "رئيسة", "رئاسة", "وزير", "وزراء", "حزب", "أحزاب", "معارضة", "مجلس النواب", "مجلس الأمة", "دستور",
            "استفتاء", "انقلاب", "تشريع", "قانون", "قوانين",
        ],
    },
    {
        "key": "conflict", "name": "Conflict & Security", "names": {"fr": "Conflits & sécurité", "ar": "النزاعات والأمن"}, "color": "#FF7A6B", "icon": "shield-alert",
        "keywords": [
            "war", "wars", "attack", "attacks", "ceasefire", "truce", "military", "army", "troops", "soldiers", "airstrike",
            "airstrikes", "air strike", "air strikes", "missile", "missiles", "drone", "drones", "militants", "insurgents",
            "rebels", "armed", "gunmen", "bombing", "bombings", "clashes", "fighting", "offensive", "invasion", "occupation",
            "hostage", "hostages", "artillery", "shelling", "frontline", "jihadist", "jihadists", "terror", "terrorism",
            "terrorist", "terrorists", "militia", "militias", "paramilitary", "troop", "battalion", "rocket", "rockets",
            "houthis", "houthi", "hezbollah", "hamas", "irgc", "drone strike", "missile strike", "air raid", "air raids",
            "tankers", "warship", "cease-fire", "gunfire", "ambush", "insurgency", "separatists", "jihadis",
            "guerre", "militaire", "armée", "troupes", "soldats", "frappe", "frappes", "missile", "missiles", "drone",
            "drones", "militants", "insurgés", "rebelles", "armés", "attentat", "attentats", "cessez-le-feu", "trêve",
            "combats", "affrontements", "offensive", "invasion", "occupation", "otages", "artillerie", "terrorisme",
            "terroriste", "milice", "milices", "roquette", "roquettes",
            "حرب", "عسكري", "عسكرية", "الجيش", "قوات", "جنود", "غارة", "غارات", "صاروخ", "صواريخ", "مسيرة", "مسيرات",
            "مسلحين", "مقاتلين", "متمردين", "هجوم", "هجمات", "تفجير", "تفجيرات", "اشتباكات", "معارك", "قتال", "هدنة",
            "وقف إطلاق النار", "عملية عسكرية", "عمليات عسكرية", "احتلال", "إرهاب", "إرهابي", "إرهابية", "أسرى", "رهائن",
            "مليشيا", "مليشيات", "صواريخ", "طائرات مسيرة", "جيش",
        ],
    },
    {
        "key": "economy", "name": "Economy & Business", "names": {"fr": "Économie & affaires", "ar": "اقتصاد وأعمال"}, "color": "#5ED6A0", "icon": "trending-up",
        "keywords": [
            "economy", "economic", "economics", "inflation", "bank", "banks", "central bank", "stock", "stocks", "market",
            "markets", "trade", "tariff", "tariffs", "gdp", "growth", "recession", "unemployment", "budget", "debt",
            "investment", "investors", "finance", "financial", "currency", "exports", "imports", "business", "company",
            "companies", "profits", "merger", "acquisition", "ipo", "tax", "taxes", "subsidy", "bond", "bonds", "imf",
            "world bank", "wto", "oecd", "prices", "cost of living", "supply chain", "manufacturing", "retail", "startup funding",
            "économie", "économique", "économiques", "inflation", "banque", "banques", "banque centrale", "bourse", "marchés",
            "marché", "commerce", "tarifs douaniers", "douanes", "croissance", "récession", "chômage", "budget", "dette",
            "investissement", "investissements", "investisseurs", "finance", "financier", "devise", "exportations",
            "importations", "entreprise", "entreprises", "affaires", "bénéfices", "fusion", "acquisition", "impôts", "taxes",
            "fmi", "banque mondiale", "pouvoir d'achat", "prix", "chaîne d'approvisionnement", "industrie",
            "اقتصاد", "اقتصادي", "اقتصادية", "تضخم", "بنك", "بنوك", "البنك المركزي", "بورصة", "أسواق", "السوق", "تجارة",
            "رسوم جمركية", "جمارك", "نمو", "ركود", "بطالة", "ميزانية", "ديون", "دين", "استثمار", "استثمارات", "تمويل",
            "مالي", "عملة", "صادرات", "واردات", "شركات", "شركة", "أعمال", "أرباح", "اندماج", "ضرائب", "صندوق النقد الدولي",
            "البنك الدولي", "أسعار", "تكلفة المعيشة", "سلاسل الإمداد", "صناعة",
        ],
    },
    {
        "key": "society", "name": "Society", "names": {"fr": "Société", "ar": "مجتمع"}, "color": "#B8A1FF", "icon": "users",
        "keywords": [
            "protest", "protests", "demonstration", "demonstrations", "rally", "rights", "human rights", "women", "gender",
            "migration", "migrants", "refugees", "asylum", "civil society", "union", "unions", "strike", "strikes", "labour",
            "labor", "housing", "poverty", "inequality", "homeless", "youth", "community", "religion", "religious",
            "minority", "minorities", "racism", "discrimination", "freedom of speech", "press freedom", "activist",
            "activists", "protesters", "demonstrators", "civil rights", "welfare", "population", "census", "diaspora",
            "manifestation", "manifestations", "grève", "grèves", "droits", "droits humains", "femmes", "migrants",
            "réfugiés", "asile", "société civile", "syndicat", "syndicats", "logement", "pauvreté", "inégalités", "jeunesse",
            "religion", "minorités", "racisme", "discrimination", "liberté de la presse", "activistes", "manifestants",
            "citoyens", "population", "recensement",
            "احتجاجات", "احتجاج", "مظاهرة", "مظاهرات", "وقفة", "حقوق", "حقوق الإنسان", "المرأة", "النساء", "هجرة",
            "مهاجرين", "لاجئين", "لجوء", "المجتمع المدني", "نقابات", "إضراب", "السكن", "الفقر", "الفوارق", "الشباب",
            "الأقليات", "العنصرية", "التمييز", "حرية الصحافة", "نشطاء", "متظاهرين", "مواطنين", "السكان", "الإحصاء",
        ],
    },
    {
        "key": "health", "name": "Health", "names": {"fr": "Santé", "ar": "صحة"}, "color": "#4FD1C5", "icon": "heart-pulse",
        "keywords": [
            "health", "hospital", "hospitals", "doctor", "doctors", "nurses", "virus", "covid", "coronavirus", "disease",
            "diseases", "outbreak", "epidemic", "pandemic", "vaccine", "vaccines", "vaccination", "world health organization",
            "cancer", "diabetes", "malaria", "cholera", "measles", "polio", "mental health", "medicine", "medical", "patients",
            "surgery", "clinic", "clinics", "who warns", "health ministry", "healthcare", "health care", "drug overdose",
            "santé", "hôpital", "hôpitaux", "médecin", "médecins", "infirmiers", "virus", "covid", "coronavirus", "maladie",
            "maladies", "épidémie", "pandémie", "vaccin", "vaccins", "vaccination", "oms", "cancer", "diabète", "paludisme",
            "choléra", "rougeole", "poliomyélite", "santé mentale", "médicament", "médicaux", "patients", "clinique",
            "ministère de la santé", "système de santé",
            "صحة", "صحي", "صحية", "مستشفى", "مستشفيات", "أطباء", "ممرضين", "فيروس", "كورونا", "كوفيد", "مرض", "أمراض",
            "وباء", "أوبئة", "جائحة", "لقاح", "لقاحات", "تطعيم", "منظمة الصحة العالمية", "سرطان", "سكري", "ملاريا",
            "كوليرا", "حصبة", "شلل الأطفال", "الصحة النفسية", "دواء", "أدوية", "طبي", "مرضى", "عيادة", "وزارة الصحة",
        ],
    },
    {
        "key": "climate", "name": "Climate & Environment", "names": {"fr": "Climat & environnement", "ar": "مناخ وبيئة"}, "color": "#7DD3FC", "icon": "leaf",
        "keywords": [
            "climate", "climate change", "global warming", "emissions", "carbon", "greenhouse", "environment",
            "environmental", "biodiversity", "pollution", "deforestation", "sustainability", "cop26", "cop27", "cop28",
            "cop29", "cop30", "cop31", "paris agreement", "drought", "heatwave", "wildfire", "wildfires", "water crisis",
            "water scarcity", "floods", "flooding", "extreme weather", "renewable energy", "solar power", "wind power",
            "climat", "changement climatique", "réchauffement", "émissions", "carbone", "environnement", "biodiversité",
            "pollution", "déforestation", "durabilité", "accord de paris", "sécheresse", "canicule", "incendies", "feux de forêt",
            "crise de l'eau", "pénurie d'eau", "inondations", "énergies renouvelables", "énergie solaire", "énergie éolienne",
            "مناخ", "تغير المناخ", "التغير المناخي", "الاحتباس الحراري", "انبعاثات", "كربون", "بيئة", "بيئي", "بيئية",
            "التنوع البيولوجي", "تلوث", "إزالة الغابات", "استدامة", "اتفاق باريس", "جفاف", "موجة حر", "حرائق الغابات",
            "أزمة المياه", "شح المياه", "فيضانات", "طقس متطرف", "طاقة متجددة", "الطاقة الشمسية", "طاقة الرياح", "كوب",
        ],
    },
    {
        "key": "disaster", "name": "Disasters & Accidents", "names": {"fr": "Catastrophes & accidents", "ar": "كوارث وحوادث"}, "color": "#FFB86B", "icon": "triangle-alert",
        "keywords": [
            "earthquake", "earthquakes", "quake", "flood", "floods", "flooding", "landslide", "landslides", "explosion",
            "explosions", "fire", "fires", "crash", "crashes", "plane crash", "helicopter crash", "train crash", "derailment",
            "collapse", "collapsed", "shipwreck", "rescue", "rescuers", "disaster", "catastrophe", "tsunami", "volcano",
            "eruption", "storm", "storms", "hurricane", "cyclone", "tornado", "mudslide", "building collapse", "dead toll",
            "séisme", "tremblement de terre", "inondation", "inondations", "glissement de terrain", "explosion", "incendie",
            "incendies", "crash", "accident d'avion", "effondrement", "naufrage", "secours", "catastrophe", "tsunami", "volcan",
            "éruption", "tempête", "ouragan", "cyclone", "tornade", "crues", "glissements de terrain", "bilan",
            "زلزال", "هزة أرضية", "فيضان", "فيضانات", "انهيار", "انهيار مبنى", "انفجار", "انفجارات", "حريق", "حرائق",
            "تحطم طائرة", "سقوط طائرة", "غرق سفينة", "إنقاذ", "كارثة", "كارثي", "تسونامي", "بركان", "ثوران", "عاصفة",
            "إعصار", "إعصار مداري", "فيضانات مفاجئة", "ضحايا", "حصيلة",
        ],
    },
    {
        "key": "technology", "name": "Technology", "names": {"fr": "Technologie", "ar": "تكنولوجيا"}, "color": "#6EA8FE", "icon": "cpu",
        "keywords": [
            "technology", "tech", "artificial intelligence", "machine learning", "cybersecurity", "cyberattack", "cyber attack",
            "cyber", "hacking", "hackers", "data breach", "software", "hardware", "chip", "chips", "semiconductor",
            "semiconductors", "startup", "startups", "chatgpt", "openai", "deepseek", "telecom", "internet", "digital",
            "5g", "robot", "robots", "robotics", "algorithm", "algorithms", "cloud computing", "quantum computing",
            "technologie", "technologies", "intelligence artificielle", "cyberattaque", "cyberattaque", "piratage", "pirates",
            "fuite de données", "logiciel", "logiciels", "puces", "semi-conducteurs", "start-up", "start-ups", "numérique",
            "télécoms", "internet", "robot", "robotique", "algorithme", "informatique", "données personnelles",
            "تكنولوجيا", "تقنية", "تقنيات", "ذكاء اصطناعي", "هجوم سيبراني", "هجمات سيبرانية", "أمن سيبراني", "اختراق",
            "تسريب بيانات", "برمجيات", "رقائق", "إنترنت", "اتصالات", "رقمي", "روبوت", "روبوتات", "خوارزمية", "حوسبة سحابية",
        ],
    },
    {
        "key": "energy", "name": "Energy", "names": {"fr": "Énergie", "ar": "طاقة"}, "color": "#F6C76B", "icon": "zap",
        "keywords": [
            "energy", "oil", "crude", "gas", "pipeline", "pipelines", "electricity", "power plant", "power grid", "nuclear",
            "renewable", "solar", "wind farm", "opec", "fuel", "petrol", "diesel", "lng", "refinery", "blackout", "grid",
            "énergie", "pétrole", "brut", "gaz", "gazoduc", "oléoduc", "électricité", "centrale", "nucléaire", "renouvelable",
            "solaire", "éolien", "opep", "carburant", "essence", "diesel", "gnl", "raffinerie", "panne d'électricité", "réseau",
            "طاقة", "نفط", "بترول", "خام", "غاز", "أنابيب", "كهرباء", "محطة", "شبكة الكهرباء", "نووي", "متجددة", "طاقة شمسية",
            "طاقة الرياح", "أوبك", "وقود", "بنزين", "ديزل", "غاز مسال", "مصفاة", "انقطاع الكهرباء",
        ],
    },
    {
        "key": "crime", "name": "Crime & Justice", "names": {"fr": "Faits divers & justice", "ar": "جرائم وقضاء"}, "color": "#F59E9E", "icon": "gavel",
        "keywords": [
            "murder", "killing", "killed", "arrested", "arrest", "arrests", "trial", "sentenced", "sentence", "convicted",
            "robbery", "kidnapping", "kidnapped", "smuggling", "trafficking", "corruption", "fraud", "scandal", "crime",
            "criminal", "prosecutor", "prosecutors", "prison", "jail", "shooting", "stabbed", "homicide", "manslaughter",
            "gang", "mafia", "bribe", "bribery", "embezzlement", "laundering",
            "meurtre", "homicide", "arrestation", "arrestations", "procès", "condamné", "condamnation", "condamne",
            "enlèvement", "trafic", "corruption", "fraude", "scandale", "crime", "criminel", "enquête", "procureur", "juge",
            "prison", "fusillade", "attaque au couteau", "bande", "mafia", "pot-de-vin", "blanchiment",
            "جريمة", "جريمة قتل", "مقتل", "اعتقال", "اعتقالات", "محاكمة", "حكم", "سجن", "اختطاف",
            "تهريب", "اتجار", "فساد", "اختلاس", "احتيال", "فضيحة", "تحقيق", "نيابة", "قاضي", "إطلاق نار", "طعن",
        ],
    },
    {
        "key": "education", "name": "Education", "names": {"fr": "Éducation", "ar": "تعليم"}, "color": "#A5B4FC", "icon": "graduation-cap",
        "keywords": [
            "school", "schools", "university", "universities", "students", "student", "teachers", "teacher", "exam", "exams",
            "education", "educational", "baccalaureate", "curriculum", "classroom", "tuition", "literacy", "academic",
            "école", "écoles", "université", "universités", "étudiants", "étudiant", "enseignants", "enseignant", "examen",
            "examens", "éducation", "baccalauréat", "bac", "programme scolaire", "classe", "frais de scolarité", "analphabétisme",
            "تعليم", "مدرسة", "مدارس", "جامعة", "جامعات", "طلاب", "تلاميذ", "أساتذة", "امتحان", "امتحانات", "بكالوريا",
            "مناهج", "قسم", "رسوم دراسية", "أمية", "تعليمي",
        ],
    },
    {
        "key": "diplomacy", "name": "Diplomacy", "names": {"fr": "Diplomatie", "ar": "دبلوماسية"}, "color": "#8FD3FF", "icon": "handshake",
        "keywords": [
            "diplomacy", "diplomatic", "summit", "talks", "negotiations", "negotiation", "foreign minister", "foreign ministry",
            "treaty", "agreement", "bilateral", "delegation", "ambassador", "embassy", "state visit", "official visit",
            "sanctions", "un security council", "security council", "united nations", "g20", "g7", "brics", "arab league",
            "african union", "peace talks", "peace deal", "peace agreement", "normalization", "signs agreement",
            "signs deal", "memorandum of understanding", "joint statement", "recognition", "ceasefire deal",
            "diplomatie", "diplomatique", "sommet", "négociations", "négociation", "ministre des affaires étrangères",
            "ministère des affaires étrangères", "traité", "accord", "bilatéral", "délégation", "ambassadeur", "ambassade",
            "visite officielle", "sanctions", "conseil de sécurité", "nations unies", "onu", "ligue arabe", "union africaine",
            "pourparlers de paix", "accord de paix", "normalisation",
            "دبلوماسية", "دبلوماسي", "قمة", "محادثات", "مفاوضات", "وزير الخارجية", "وزارة الخارجية", "معاهدة", "اتفاق",
            "اتفاقية", "ثنائي", "وفد", "سفير", "سفارة", "زيارة رسمية", "عقوبات", "مجلس الأمن", "الأمم المتحدة",
            "مجموعة العشرين", "بريكس", "الجامعة العربية", "الاتحاد الأفريقي", "مفاوضات السلام", "تطبيع",
        ],
    },
    {
        "key": "sports", "name": "Sports", "names": {"fr": "Sport", "ar": "رياضة"}, "color": "#86EFAC", "icon": "trophy",
        "keywords": [
            "sport", "sports", "football", "soccer", "match", "matches", "league", "olympic", "olympics", "world cup",
            "tennis", "basketball", "transfer", "goal", "goals", "coach", "afcon", "fifa", "uefa", "stadium",
            "tournament", "championship", "champions league", "premier league", "la liga", "serie a", "ligue 1", "botola",
            "athlete", "athletes", "marathon", "boxing", "cricket", "rugby", "handball", "volleyball", "formula one", "f1",
            "sport", "sports", "football", "match", "matchs", "ligue", "olympique", "jeux olympiques", "coupe du monde",
            "tennis", "basket", "transfert", "but", "buts", "entraîneur", "afcon", "fifa", "uefa", "stade", "tournoi",
            "championnat", "ligue des champions", "athlète", "marathon", "boxe", "rugby", "handball", "volley", "formule 1",
            "رياضة", "رياضي", "كرة القدم", "مباراة", "مباريات", "الدوري", "أولمبياد", "الألعاب الأولمبية", "كأس العالم",
            "تنس", "كرة السلة", "انتقالات", "هدف", "أهداف", "مدرب", "كأس أفريقيا", "كأس الأمم الأفريقية", "فيفا", "يويفا", "ملعب",
            "بطولة", "دوري أبطال", "منتخب", "لاعب", "لاعبين", "ألعاب القوى", "ماراثون", "ملاكمة", "رغبي", "فورمولا",
        ],
    },
    {
        "key": "culture", "name": "Culture", "names": {"fr": "Culture", "ar": "ثقافة"}, "color": "#E8B4FF", "icon": "palette",
        "keywords": [
            "culture", "cultural", "art", "arts", "artist", "film", "films", "movie", "cinema", "music", "concert", "festival",
            "festivals", "museum", "museums", "book", "books", "theatre", "theater", "heritage", "unesco", "exhibition",
            "literature", "author", "novel", "fashion", "architecture", "archaeology", "archaeological", "opera", "album",
            "culture", "culturel", "culturelle", "art", "arts", "artiste", "film", "films", "cinéma", "musique", "concert",
            "festival", "festivals", "musée", "musées", "livre", "livres", "théâtre", "patrimoine", "unesco", "exposition",
            "littérature", "écrivain", "roman", "mode", "architecture", "archéologie", "opéra", "album",
            "ثقافة", "ثقافي", "فن", "فنون", "فنان", "فنانين", "فيلم", "أفلام", "سينما", "موسيقى", "حفل", "مهرجان",
            "مهرجانات", "متحف", "متاحف", "كتاب", "كتب", "مسرح", "تراث", "يونسكو", "معرض", "أدب", "رواية", "كاتب",
            "موضة", "عمارة", "آثار", "أوبرا", "ألبوم",
        ],
    },
    {
        "key": "travel", "name": "Travel & Tourism", "names": {"fr": "Voyage & tourisme", "ar": "سفر وسياحة"}, "color": "#93C5FD", "icon": "plane",
        "keywords": [
            "travel", "tourism", "tourist", "tourists", "airline", "airlines", "flight", "flights", "airport", "airports",
            "hotel", "hotels", "visa", "visas", "aviation", "airport", "aircraft", "airline strike", "resort", "destination",
            "pilgrimage", "hajj", "umrah", "vaccination passport",
            "voyage", "voyages", "tourisme", "touriste", "touristes", "compagnie aérienne", "vol", "vols", "aéroport",
            "aéroports", "hôtel", "hôtels", "visa", "visas", "aviation", "avion", "station balnéaire", "destination",
            "pèlerinage", "hajj", "omra",
            "سياحة", "سفر", "سائح", "سياح", "شركة طيران", "رحلة", "رحلات", "مطار", "مطارات", "فندق", "فنادق",
            "تأشيرة", "طيران", "طائرة", "وجهة", "حج", "عمرة", "منتجع",
        ],
    },
    {
        "key": "science", "name": "Science & Space", "names": {"fr": "Science & espace", "ar": "علوم وفضاء"}, "color": "#7DD3FC", "icon": "telescope",
        "keywords": [
            "science", "scientific", "research", "study", "studies", "scientists", "researchers", "discovery", "nasa", "esa",
            "space", "spacecraft", "satellite", "rocket", "launch", "astronomers", "astronomy", "telescope", "mars", "moon",
            "lunar", "mission", "space agency", "quantum", "physics", "chemistry", "biology", "genome", "dna", "fossil",
            "science", "scientifique", "recherche", "étude", "études", "scientifiques", "chercheurs", "découverte", "nasa",
            "esa", "espace", "vaisseau spatial", "satellite", "fusée", "lancement", "astronomes", "astronomie", "télescope",
            "mars", "lune", "lunaire", "mission", "agence spatiale", "physique", "chimie", "biologie", "génome", "adn", "fossile",
            "علم", "علمي", "بحث", "دراسة", "دراسات", "علماء", "باحثين", "اكتشاف", "ناسا", "الفضاء", "مركبة فضائية",
            "قمر صناعي", "صاروخ", "إطلاق", "فلك", "تلسكوب", "المريخ", "القمر", "مهمة فضائية", "فيزياء", "كيمياء", "أحياء", "حمض نووي",
        ],
    },
    {
        "key": "general", "name": "General", "names": {"fr": "Général", "ar": "عام"}, "color": "#94A3B8", "icon": "newspaper",
        "keywords": [],
    },
]


@lru_cache
def categories() -> dict[str, dict[str, Any]]:
    return {c["key"]: c for c in CATEGORY_DEFS}


def category_name(key: str, locale: str = "en") -> str:
    c = categories().get(key)
    if not c:
        return key
    if locale in c.get("names", {}):
        return c["names"][locale]
    return c["name"]


# Region alias lookup helper (normalised at import time by parser).
def normalized_region_aliases() -> list[tuple[str, str]]:
    pairs: list[tuple[str, str]] = []
    for r in REGION_DEFS:
        for alias in r["aliases"]:
            pairs.append((normalize_match(alias), r["key"]))
    return sorted(set(pairs), key=lambda x: -len(x[0]))
