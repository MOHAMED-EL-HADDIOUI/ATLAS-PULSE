"""Curated publisher feed registry and source-tier policy."""
from __future__ import annotations

import json
import re
from functools import lru_cache
from typing import Any
from urllib.parse import urlsplit

from ..config import DATA_DIR
from ..text import domain_of

MACRO_NAMES = ["Africa", "Middle East", "Europe", "Asia", "North America", "South America", "Oceania"]

# Well-known news domains that frequently appear in GDELT results even when we do
# not ingest their feed directly. Tier expresses editorial scale, not article truth.
TIER1_DOMAINS = {
    "reuters.com", "apnews.com", "afp.com", "nytimes.com", "wsj.com", "washingtonpost.com", "theguardian.com",
    "bbc.co.uk", "bbc.com", "aljazeera.com", "aljazeera.net", "france24.com", "dw.com", "lemonde.fr",
    "lefigaro.fr", "liberation.fr", "lesechos.fr", "elpais.com", "elmundo.es", "ft.com", "bloomberg.com",
    "economist.com", "npr.org", "cnn.com", "abcnews.go.com", "nbcnews.com", "cbsnews.com", "skynews.com",
    "euronews.com", "rfi.fr", "ansa.it", "corriere.it", "repubblica.it", "timesofindia.indiatimes.com",
    "thehindu.com", "scmp.com", "straitstimes.com", "japantimes.co.jp", "asia.nikkei.com", "cbc.ca",
    "theglobeandmail.com", "smh.com.au", "abc.net.au", "dawn.com", "hurriyetdailynews.com", "arabnews.com",
    "thenationalnews.com", "haaretz.com", "tehrantimes.com", "aa.com.tr", "africanews.com", "jeuneafrique.com",
    "premiumtimesng.com", "punchng.com", "sabcnews.com", "g1.globo.com", "clarin.com", "lanacion.com.ar",
    "eltiempo.com", "eluniverso.com", "elcomercio.pe", "rpp.pe", "elpais.com.uy", "nacion.com", "prensalibre.com",
    "globo.com", "uol.com.br", "folha.uol.com.br", "estadao.com.br", "infobae.com", "biobiochile.cl",
    "emol.com", "latercera.com", "elcolombiano.com", "semana.com", "gestion.pe", "elcomercio.com",
    "primicias.ec", "eldeber.com.bo", "abc.com.py", "ultimahora.com", "thestar.com", "ctvnews.ca",
    "nationalpost.com", "lapresse.ca", "radio-canada.ca", "ledevoir.com", "mexiconewsdaily.com",
    "eluniversal.com.mx", "milenio.com", "expansion.mx", "proceso.com.mx", "hespress.com", "le360.ma",
    "medias24.com", "lavieeco.com", "yabiladi.com", "mapnews.ma", "telquel.ma", "ledesk.ma", "barlamane.com",
    "challenge.ma", "leconomiste.com", "lematin.ma", "moroccoworldnews.com", "northafricapost.com",
    "tsa-algerie.com", "aps.dz", "elwatan-dz.com", "tap.info.tn", "libyaobserver.ly", "libyaherald.com",
    "sudantribune.com", "dabangasudan.org", "theeastafrican.co.ke", "nation.africa", "news24.com",
    "iol.co.za", "myjoyonline.com", "ghanaweb.com", "addisstandard.com", "garoweonline.com", "hiiraan.com",
    "dailynews.co.tz", "newsday.co.zw", "namibian.com.na", "newtimes.co.rw", "journalducameroun.com",
    "seneweb.com", "maliactu.net", "tchadinfos.com", "saharamedias.net", "kyivindependent.com",
    "pravda.com.ua", "kyivpost.com", "themoscowtimes.com", "meduza.io", "novayagazeta.eu", "tvn24.pl",
    "tagesschau.de", "spiegel.de", "zeit.de", "faz.net", "sueddeutsche.de", "svt.se", "dn.se", "nrk.no",
    "aftenposten.no", "dr.dk", "politiken.dk", "yle.fi", "nos.nl", "nrc.nl", "lesoir.be", "rtbf.be",
    "swissinfo.ch", "srf.ch", "kathimerini.gr", "naftemporiki.gr", "hotnews.ro", "agerpres.ro", "bta.bg",
    "dennikn.sk", "telex.hu", "index.hu", "timesofisrael.com", "jpost.com", "972mag.com", "middleeasteye.net",
    "newarab.com", "aawsat.com", "alarabiya.net", "skynewsarabia.com", "gulfnews.com", "khaleejtimes.com",
    "jordantimes.com", "lorientlejour.com", "naharnet.com", "rudaw.net", "shafaq.com", "enabbaladi.net",
    "sana.sy", "dohanews.co", "thepeninsulaqatar.com", "saudigazette.com.sa", "dailysabah.com", "trtworld.com",
    "thejakartapost.com", "jakartaglobe.id", "tempo.co", "philstar.com", "inquirer.net", "rappler.com",
    "malaymail.com", "nst.com.my", "bangkokpost.com", "vnexpress.net", "vietnamnews.vn", "koreaherald.com",
    "koreatimes.co.kr", "yna.co.kr", "channelnewsasia.com", "thedailystar.net", "geo.tv", "tolonews.com",
    "khaama.com", "kathmandupost.com", "irrawaddy.com", "phnompenhpost.com", "dailymirror.lk", "rnz.co.nz",
    "nzherald.co.nz", "stuff.co.nz", "9news.com.au", "sbs.com.au", "fijitimes.com.fj", "islandsbusiness.com",
    "independent.co.uk", "telegraph.co.uk", "politico.com", "thehill.com", "axios.com", "vox.com", "propublica.org",
    "latimes.com", "sfchronicle.com", "chicagotribune.com", "texastribune.org", "miamiherald.com",
    "seattletimes.com", "bostonglobe.com", "pbs.org", "foreignpolicy.com", "foreignaffairs.com",
    "middleeastmonitor.com", "press.tv", "franceinfo.fr", "francetvinfo.fr", "bfmtv.com", "20minutes.fr",
    "lepoint.fr", "lexpress.fr", "nouvelobs.com", "courrierinternational.com", "mediapart.fr", "humanite.fr",
    "lavanguardia.com", "eldiario.es", "elconfidencial.com", "publico.pt", "observador.pt", "expresso.pt",
    "rainews.it", "ilsole24ore.com", "lastampa.it", "messaggero.it", "repubblica.it", "hln.be", "demorgen.be",
    "telegraaf.nl", "ad.nl", "volkskrant.nl", "gulf-times.com", "zawya.com", "egyptindependent.com",
    "ahram.org.eg", "dailynewsegypt.com", "madamasr.com", "al-monitor.com", "ammonnews.net", "royanews.tv",
    "petra.gov.jo", "wafa.ps", "maannews.net", "aljazeeramubasher.net", "bbc.com/arabic", "skynewsarabia.com",
}

TIER2_DOMAINS = {
    "hespress.com", "le360.ma", "medias24.com", "lavieeco.com", "yabiladi.com", "ledesk.ma", "challenge.ma",
    "northafricapost.com", "moroccolatestnews.com", "moroccoworldnews.com", "barlamane.com", "alyaoum24.com",
}
TIER2_TLDS = {"news", "press", "media", "today", "times", "post", "daily", "journal", "gazette", "herald", "tribune", "observer", "chronicle", "review", "online", "africa", "asia", "world", "live", "tv", "radio"}

OFFICIAL_HOST_SUFFIXES = (".gov", ".gov.uk", ".gov.ma", ".gov.fr", ".gov.ae", ".gov.sa", ".gov.eg", ".gov.ng", ".gov.za", ".gov.in", ".gov.au", ".gov.ca", ".gouv.fr", ".europa.eu", ".un.org", ".who.int", ".int", ".mil", ".gov.tn", ".gov.dz", ".gov.jo", ".gov.qa", ".gov.kw", ".gov.bh", ".gov.om", ".gov.pk", ".gov.bd", ".gov.sg", ".gov.my", ".gov.ph", ".gov.br", ".gov.ar", ".gov.mx", ".gov.co", ".gov.pe", ".gov.cl", ".gov.ec", ".gov.bo", ".gov.uy", ".gov.py", ".gov.tr", ".gov.ir", ".gov.iq", ".gov.sy", ".gov.lb", ".gov.ly", ".gov.sd", ".gov.et", ".gov.ke", ".gov.gh", ".gov.ug", ".gov.tz", ".gov.zw", ".gov.zm", ".gov.na", ".gov.bw", ".gov.rw", ".gov.cd", ".gov.cm", ".gov.sn", ".gov.ci", ".gov.ml", ".gov.bf", ".gov.ne", ".gov.td", ".gov.mr", ".gov.ma", ".gov.es", ".gov.it", ".gov.de", ".gov.nl", ".gov.be", ".gov.se", ".gov.no", ".gov.dk", ".gov.fi", ".gov.pl", ".gov.cz", ".gov.sk", ".gov.hu", ".gov.ro", ".gov.gr", ".gov.pt", ".gov.ie", ".gov.at", ".gov.ch", ".gov.ru", ".gov.ua", ".gov.cn", ".gov.jp", ".gov.kr", ".gov.id", ".gov.th", ".gov.vn", ".gov.kz", ".gov.uz", ".gov.az", ".gov.ge", ".gov.am", ".gov.by", ".gov.md", ".gov.al", ".gov.ba", ".gov.rs", ".gov.me", ".gov.mk", ".gov.xk")

RELIABILITY_WEIGHTS = {1: 1.0, 2: 0.8, 3: 0.58}


@lru_cache(maxsize=1)
def _load() -> dict[str, Any]:
    raw = json.loads((DATA_DIR / "feeds.json").read_text(encoding="utf-8"))
    feeds = raw["feeds"]
    by_id = {f["id"]: f for f in feeds}
    by_domain: dict[str, dict[str, Any]] = {}
    for f in feeds:
        dom = domain_of(f["url"])
        if dom and dom not in by_domain:
            by_domain[dom] = f
    return {"feeds": feeds, "by_id": by_id, "by_domain": by_domain}


def all_feeds() -> list[dict[str, Any]]:
    return _load()["feeds"]


def get_feed(feed_id: str) -> dict[str, Any] | None:
    return _load()["by_id"].get(feed_id)


def feed_for_url(url: str) -> dict[str, Any] | None:
    return _load()["by_domain"].get(domain_of(url))


def is_official_domain(domain: str) -> bool:
    return any(domain.endswith(suffix) or domain == suffix.lstrip(".") for suffix in OFFICIAL_HOST_SUFFIXES)


def source_profile(domain: str, name: str | None = None) -> dict[str, Any]:
    """Return the editorial tier profile for a publisher domain (documented policy)."""
    dom = (domain or "").lower()
    feed = feed_for_url(f"https://{dom}") if dom else None
    official = bool(feed and feed.get("official")) or is_official_domain(dom)
    state_affiliated = bool(feed and feed.get("state_affiliated"))
    note = feed.get("note", "") if feed else ""
    if feed:
        tier = int(feed.get("tier", 2))
        if not name:
            name = feed.get("name")
    elif dom in TIER1_DOMAINS or official:
        tier = 1
    elif dom in TIER2_DOMAINS:
        tier = 2
    else:
        tld_labels = set(re.split(r"[.\-]", dom)) if dom else set()
        tier = 2 if (tld_labels & TIER2_TLDS) else 3
    return {
        "domain": dom,
        "name": name or dom or "Unknown source",
        "tier": tier,
        "tier_label": {1: "Established international / national", 2: "Established regional / digital", 3: "Unrated / unknown"}[tier],
        "weight": RELIABILITY_WEIGHTS.get(tier, 0.58),
        "official": official,
        "state_affiliated": state_affiliated,
        "note": note,
    }


def _region_macro_names(region_key: str, region_countries: set[str]) -> set[str]:
    from .catalog import load_countries

    names: set[str] = set()
    for c in load_countries():
        if c["code"] in region_countries:
            names.add(c["macro_region"])
    return names & set(MACRO_NAMES)


def select_feeds(parsed: dict[str, Any], official: bool | None = None, max_feeds: int = 52) -> list[dict[str, Any]]:
    """Select feeds relevant to a parsed query.

    - global: global-scope wires + curated home feeds from every region
    - region: feeds from countries in the region + regional/pan feeds + global wires
    - country/city: local feeds + regional feeds for that macro region + global wires
    """
    from .catalog import get_country, get_region

    feeds = all_feeds()
    scope = parsed.get("target_type", "global")
    region_key = parsed.get("region")
    country_code = parsed.get("country")
    selected: list[dict[str, Any]] = []

    if scope == "global" or (not country_code and (not region_key or region_key == "global")):
        selected = [f for f in feeds if f["scope"] == "global" or f.get("global_home")]
    elif scope == "region" and region_key:
        region = get_region(region_key)
        codes = set(region["country_codes"]) if region else set()
        macros = _region_macro_names(region_key, codes)
        selected = [
            f for f in feeds
            if f["scope"] == "global"
            or (set(f["countries"]) & codes)
            or (set(f.get("regions") or []) & macros)
        ]
    else:
        country = get_country(country_code)
        macro = country.get("macro_region") if country else None
        selected = [
            f for f in feeds
            if f["scope"] == "global"
            or (country_code and country_code in f["countries"])
            or (macro and macro in (f.get("regions") or []))
        ]

    if official is not None:
        selected = [f for f in selected if bool(f.get("official")) == official]

    # Keep local / regional feeds ahead of generic wires when trimming, then restore
    # a deterministic order so tests and UI stay stable.
    if len(selected) > max_feeds:
        order = {f["id"]: i for i, f in enumerate(feeds)}
        ranked = sorted(selected, key=lambda f: (0 if f.get("official") else 1, f.get("tier", 3), 0 if f["scope"] != "global" else 1, order[f["id"]]))
        keep = {f["id"] for f in ranked[:max_feeds]}
        selected = [f for f in selected if f["id"] in keep]
    return selected
