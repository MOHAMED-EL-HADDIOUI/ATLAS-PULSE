"""Compile the curated publisher feed registry -> backend/app/data/feeds.json.

Every URL in this registry was verified to return a parseable RSS/Atom document
at build time (see .cache/assets/working_feeds.txt). Feeds fail in the wild;
the provider treats each feed independently and reports failures gracefully.
"""
from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "backend" / "app" / "data" / "feeds.json"
WORKING = ROOT / ".cache" / "assets" / "working_feeds.txt"

FEEDS: list[dict] = []


def F(fid, name, url, lang, countries=None, tier=2, scope=None, regions=None,
      official=False, global_home=False, state_affiliated=False, category=None, note=""):
    countries = countries or []
    regions = regions or []
    if scope is None:
        scope = "global" if not countries and not regions else ("regional" if regions and not countries else "country")
    FEEDS.append({
        "id": fid, "name": name, "url": url, "language": lang,
        "countries": countries, "regions": regions, "scope": scope,
        "official": official, "tier": tier, "global_home": global_home,
        "state_affiliated": state_affiliated, "category_focus": category, "note": note,
    })


# ── Global wires ──────────────────────────────────────────────────────────────
F("bbc-world", "BBC News", "https://feeds.bbci.co.uk/news/world/rss.xml", "en", ["GB"], 1, "global")
F("bbc-home", "BBC News", "https://feeds.bbci.co.uk/news/rss.xml", "en", ["GB"], 1, "country", global_home=True)
F("aljazeera", "Al Jazeera", "https://www.aljazeera.com/xml/rss/all.xml", "en", ["QA"], 1, "global")
F("france24-en", "France 24", "https://www.france24.com/en/rss", "en", ["FR"], 1, "global")
F("france24-fr", "France 24", "https://www.france24.com/fr/rss", "fr", ["FR"], 1, "global")
F("france24-ar", "France 24", "https://www.france24.com/ar/rss", "ar", ["FR"], 1, "global")
F("dw-en-world", "Deutsche Welle", "https://rss.dw.com/rdf/rss-en-world", "en", ["DE"], 1, "global")
F("dw-en-all", "Deutsche Welle", "https://rss.dw.com/rdf/rss-en-all", "en", ["DE"], 1, "country", global_home=True)
F("npr-world", "NPR", "https://feeds.npr.org/1004/rss.xml", "en", ["US"], 1, "global")
F("npr-news", "NPR", "https://feeds.npr.org/1001/rss.xml", "en", ["US"], 1, "country", global_home=True)
F("cnn-world", "CNN", "http://rss.cnn.com/rss/edition_world.rss", "en", ["US"], 1, "global")
F("nyt-world", "The New York Times", "https://rss.nytimes.com/services/xml/rss/nyt/World.xml", "en", ["US"], 1, "global")
F("nyt-home", "The New York Times", "https://rss.nytimes.com/services/xml/rss/nyt/HomePage.xml", "en", ["US"], 1, "country", global_home=True)
F("un-news", "UN News", "https://news.un.org/feed/subscribe/en/news/all/rss.xml", "en", [], 1, "global", official=True)
F("rfi-en", "RFI", "https://www.rfi.fr/en/rss", "en", ["FR"], 1, "global")
F("rfi-fr", "RFI", "https://www.rfi.fr/fr/rss", "fr", ["FR"], 1, "global")
F("euronews", "Euronews", "https://www.euronews.com/rss?level=theme&name=news", "en", [], 1, "global", regions=["Europe"])
F("bbc-arabic", "BBC Arabic", "https://feeds.bbci.co.uk/arabic/rss.xml", "ar", ["GB"], 1, "global")
F("sky-world", "Sky News", "https://feeds.skynews.com/feeds/rss/world.xml", "en", ["GB"], 1, "global")
F("sky-home", "Sky News", "https://feeds.skynews.com/feeds/rss/home.xml", "en", ["GB"], 1, "country", global_home=True)
F("ft-home", "Financial Times", "https://www.ft.com/rss/home", "en", ["GB"], 1, "country", global_home=True)

# ── Morocco ───────────────────────────────────────────────────────────────────
F("hespress-ar", "Hespress", "https://www.hespress.com/feed", "ar", ["MA"], 2)
F("hespress-fr", "Hespress", "https://fr.hespress.com/feed", "fr", ["MA"], 2)
F("medias24", "Medias24", "https://medias24.com/feed/", "fr", ["MA"], 2)
F("lavieeco", "La Vie Éco", "https://www.lavieeco.com/feed/", "fr", ["MA"], 2)
F("yabiladi", "Yabiladi", "https://www.yabiladi.com/rss/", "fr", ["MA"], 2)
F("north-africa-post", "North Africa Post", "https://northafricapost.com/feed/", "en", ["MA"], 2, regions=["Africa"])
F("barlamane", "Barlamane", "https://www.barlamane.com/feed/", "ar", ["MA"], 2)
F("challenge-ma", "Challenge.ma", "https://www.challenge.ma/feed/", "fr", ["MA"], 2)
F("ledesk", "Le Desk", "https://ledesk.ma/feed/", "fr", ["MA"], 2)
F("map-en", "Maghreb Arabe Presse (MAP)", "https://www.mapnews.ma/en/rss", "en", ["MA"], 1, official=True)
F("map-ar", "وكالة المغرب العربي للأنباء (MAP)", "https://www.mapnews.ma/ar/rss", "ar", ["MA"], 1, official=True)

# ── France ────────────────────────────────────────────────────────────────────
F("lemonde-une", "Le Monde", "https://www.lemonde.fr/rss/une.xml", "fr", ["FR"], 1, global_home=True)
F("lemonde-intl", "Le Monde", "https://www.lemonde.fr/international/rss_full.xml", "fr", ["FR"], 1)
F("lefigaro", "Le Figaro", "https://www.lefigaro.fr/rss/figaro_actualites.xml", "fr", ["FR"], 1)
F("francetvinfo", "France Télévisions", "https://www.francetvinfo.fr/titres.rss", "fr", ["FR"], 1)
F("lexpress", "L'Express", "https://www.lexpress.fr/rss/lexpress.xml", "fr", ["FR"], 1)
F("courrier-intl", "Courrier International", "https://www.courrierinternational.com/feed/all/rss.xml", "fr", ["FR"], 2)

# ── Middle East ───────────────────────────────────────────────────────────────
F("arabnews", "Arab News", "https://www.arabnews.com/rss.xml", "en", ["SA"], 1, global_home=True)
F("arabnews-me", "Arab News", "https://www.arabnews.com/taxonomy/term/2/feed", "en", ["SA"], 1, regions=["Middle East"])
F("thenational", "The National", "https://www.thenationalnews.com/arc/outboundfeeds/rss/?outputType=xml", "en", ["AE"], 1)
F("mee", "Middle East Eye", "https://www.middleeasteye.net/rss", "en", [], 1, regions=["Middle East"], global_home=True)
F("mem", "Middle East Monitor", "https://www.middleeastmonitor.com/feed/", "en", [], 2, regions=["Middle East"])
F("haaretz", "Haaretz", "https://www.haaretz.com/srv/haaretz-latest-headlines", "en", ["IL"], 1)
F("tehrantimes", "Tehran Times", "https://www.tehrantimes.com/rss", "en", ["IR"], 2, state_affiliated=True, note="Iranian state-affiliated outlet")
F("dailynewsegypt", "Daily News Egypt", "https://www.dailynewsegypt.com/feed/", "en", ["EG"], 2)
F("dohanews", "Doha News", "https://dohanews.co/feed/", "en", ["QA"], 2)
F("royanews", "Roya News", "https://en.royanews.tv/rss", "en", ["JO"], 2)
F("hurriyet", "Hürriyet Daily News", "https://www.hurriyetdailynews.com/rss", "en", ["TR"], 1)
F("aa-en", "Anadolu Agency", "https://www.aa.com.tr/en/rss/default?cat=guncel", "en", ["TR"], 1, state_affiliated=True, note="Turkish state-run news agency")
F("972mag", "+972 Magazine", "https://972mag.com/feed/", "en", ["IL"], 2)
F("sana-en", "SANA", "https://sana.sy/en/?feed=rss2", "en", ["SY"], 1, official=True, state_affiliated=True, note="Syrian state news agency")
F("enabbaladi", "Enab Baladi", "https://english.enabbaladi.net/feed/", "en", ["SY"], 2)
F("libyaherald", "Libya Herald", "https://libyaherald.com/feed/", "en", ["LY"], 2)

# ── North Africa (beyond Morocco) ─────────────────────────────────────────────
F("tsa-algerie", "TSA Algérie", "https://www.tsa-algerie.com/feed/", "fr", ["DZ"], 2)
F("dabanga", "Radio Dabanga", "https://www.dabangasudan.org/en/feed", "en", ["SD"], 2)
F("saharamedias", "Sahara Media", "https://saharamedias.net/feed/", "ar", ["MR"], 2)

# ── Sub-Saharan Africa ────────────────────────────────────────────────────────
F("africanews", "Africanews", "https://www.africanews.com/feed/rss", "en", [], 1, regions=["Africa"], global_home=True)
F("jeuneafrique", "Jeune Afrique", "https://www.jeuneafrique.com/feed/", "fr", [], 1, regions=["Africa"], global_home=True)
F("africareport", "The Africa Report", "https://www.theafricareport.com/feed/", "en", [], 1, regions=["Africa"])
F("sabcnews", "SABC News", "https://www.sabcnews.com/sabcnews/feed/", "en", ["ZA"], 1)
F("iol", "IOL", "https://www.iol.co.za/rss", "en", ["ZA"], 2)
F("premiumtimes", "Premium Times", "https://www.premiumtimesng.com/feed", "en", ["NG"], 1, global_home=True)
F("punchng", "Punch", "https://punchng.com/feed/", "en", ["NG"], 1)
F("vanguardngr", "Vanguard", "https://www.vanguardngr.com/feed/", "en", ["NG"], 2)
F("dailypost-ng", "Daily Post", "https://dailypost.ng/feed/", "en", ["NG"], 2)
F("myjoyonline", "MyJoyOnline", "https://www.myjoyonline.com/feed/", "en", ["GH"], 2)
F("garoweonline", "Garowe Online", "https://www.garoweonline.com/en/rss", "en", ["SO"], 2)
F("dailynews-tz", "Daily News Tanzania", "https://dailynews.co.tz/feed/", "en", ["TZ"], 2)
F("newsday-zw", "NewsDay", "https://www.newsday.co.zw/feed/", "en", ["ZW"], 2)
F("journalducameroun", "Journal du Cameroun", "https://www.journalducameroun.com/feed/", "fr", ["CM"], 2)
F("maliactu", "Mali Actu", "https://maliactu.net/feed/", "fr", ["ML"], 2)
F("tchadinfos", "Tchadinfos", "https://tchadinfos.com/feed/", "fr", ["TD"], 2)

# ── Europe ────────────────────────────────────────────────────────────────────
F("dw-de", "Deutsche Welle", "https://rss.dw.com/rdf/rss-de-all", "de", ["DE"], 1)
F("tagesschau", "tagesschau", "https://www.tagesschau.de/xml/rss2/", "de", ["DE"], 1)
F("zeit", "Die Zeit", "https://newsfeed.zeit.de/index", "de", ["DE"], 1)
F("sueddeutsche", "Süddeutsche Zeitung", "https://rss.sueddeutsche.de/rss/Topthemen", "de", ["DE"], 1)
F("elpais", "El País", "https://feeds.elpais.com/mrss-s/pages/ep/site/elpais.com/portada", "es", ["ES"], 1)
F("elmundo", "El Mundo", "https://e00-elmundo.uecdn.es/elmundo/rss/portada.xml", "es", ["ES"], 1)
F("lavanguardia", "La Vanguardia", "https://www.lavanguardia.com/rss/home.xml", "es", ["ES"], 1)
F("ansa", "ANSA", "https://www.ansa.it/sito/notizie/topnews/topnews_rss.xml", "it", ["IT"], 1)
F("corriere", "Corriere della Sera", "https://xml2.corriereobjects.it/rss/homepage.xml", "it", ["IT"], 1)
F("rainews", "Rai News", "https://www.rainews.it/rss/tutti", "it", ["IT"], 1)
F("nos", "NOS", "https://feeds.nos.nl/nosnieuwsalgemeen", "nl", ["NL"], 1)
F("telegraaf", "De Telegraaf", "https://www.telegraaf.nl/rss", "nl", ["NL"], 2)
F("hln", "Het Laatste Nieuws", "https://www.hln.be/rss.xml", "nl", ["BE"], 2)
F("svt", "SVT Nyheter", "https://www.svt.se/rss.xml", "sv", ["SE"], 1)
F("dn", "Dagens Nyheter", "https://www.dn.se/rss/", "sv", ["SE"], 1)
F("nrk", "NRK", "https://www.nrk.no/toppsaker.rss", "no", ["NO"], 1)
F("aftenposten", "Aftenposten", "https://www.aftenposten.no/rss", "no", ["NO"], 1)
F("dr-nyheder", "DR Nyheder", "https://www.dr.dk/nyheder/service/feeds/allenyheder", "da", ["DK"], 1)
F("kyivpost", "Kyiv Post", "https://www.kyivpost.com/feed", "en", ["UA"], 1)
F("dennikn", "Denník N", "https://dennikn.sk/feed/", "sk", ["SK"], 1)
F("telex", "Telex", "https://telex.hu/rss", "hu", ["HU"], 1)
F("hotnews", "HotNews", "https://hotnews.ro/feed", "ro", ["RO"], 1)
F("naftemporiki", "Naftemporiki", "https://www.naftemporiki.gr/feed/", "el", ["GR"], 1)
F("eu-press", "European Commission", "https://ec.europa.eu/commission/presscorner/api/rss?language=en", "en", [], 1, "regional", regions=["Europe"], official=True)
F("gov-uk", "GOV.UK", "https://www.gov.uk/search/news-and-communications.atom", "en", ["GB"], 1, official=True)

# ── Asia ──────────────────────────────────────────────────────────────────────
F("toi-top", "The Times of India", "https://timesofindia.indiatimes.com/rssfeedstopstories.cms", "en", ["IN"], 1, global_home=True)
F("toi-world", "The Times of India", "https://timesofindia.indiatimes.com/rssfeeds/296589292.cms", "en", ["IN"], 1)
F("thehindu-national", "The Hindu", "https://www.thehindu.com/news/national/feeder/default.rss", "en", ["IN"], 1)
F("thehindu-intl", "The Hindu", "https://www.thehindu.com/news/international/feeder/default.rss", "en", ["IN"], 1)
F("ht-india", "Hindustan Times", "https://www.hindustantimes.com/feeds/rss/india-news/rssfeed.xml", "en", ["IN"], 1)
F("ie-india", "The Indian Express", "https://indianexpress.com/section/india/feed/", "en", ["IN"], 1)
F("ie-world", "The Indian Express", "https://indianexpress.com/section/world/feed/", "en", ["IN"], 1)
F("ndtv", "NDTV", "https://feeds.feedburner.com/ndtvnews-top-stories", "en", ["IN"], 1)
F("dawn", "Dawn", "https://www.dawn.com/feeds/home", "en", ["PK"], 1)
F("geo-tv", "Geo News", "https://www.geo.tv/rss/1/1", "en", ["PK"], 1)
F("dailystar-bd", "The Daily Star", "https://www.thedailystar.net/news/rss.xml", "en", ["BD"], 1)
F("nikkei-asia", "Nikkei Asia", "https://asia.nikkei.com/rss/feed/nar", "en", ["JP"], 1, global_home=True)
F("japantimes", "The Japan Times", "https://www.japantimes.co.jp/feed/", "en", ["JP"], 1)
F("nhk", "NHK", "https://www3.nhk.or.jp/rss/news/cat0.xml", "ja", ["JP"], 1)
F("koreatimes", "The Korea Times", "https://www.koreatimes.co.kr/www/rss/rss.xml", "en", ["KR"], 1)
F("scmp", "South China Morning Post", "https://www.scmp.com/rss/91/feed", "en", ["HK"], 1)
F("cna", "CNA", "https://www.channelnewsasia.com/api/v1/rss-outbound-feed?_format=xml", "en", ["SG"], 1)
F("straitstimes-world", "The Straits Times", "https://www.straitstimes.com/news/world/rss.xml", "en", ["SG"], 1)
F("vnexpress", "VnExpress", "https://vnexpress.net/rss/tin-moi-nhat.rss", "vi", ["VN"], 1)
F("vnexpress-intl", "VnExpress International", "https://e.vnexpress.net/rss/news.rss", "en", ["VN"], 1)
F("rappler", "Rappler", "https://www.rappler.com/feed/", "en", ["PH"], 1)
F("malaymail", "Malay Mail", "https://www.malaymail.com/feed/rss/malaysia", "en", ["MY"], 1)
F("akipress", "AKIpress", "https://akipress.com/rss/news.rss", "en", ["KG"], 2)

# ── Oceania ───────────────────────────────────────────────────────────────────
F("abc-au", "ABC News Australia", "https://www.abc.net.au/news/feed/51120/rss.xml", "en", ["AU"], 1, global_home=True)
F("abc-au-world", "ABC News Australia", "https://www.abc.net.au/news/feed/45910/rss.xml", "en", ["AU"], 1)
F("smh", "The Sydney Morning Herald", "https://www.smh.com.au/rss/feed.xml", "en", ["AU"], 1)
F("sbs-au", "SBS News", "https://www.sbs.com.au/news/topic/latest/feed", "en", ["AU"], 1)
F("stuff-nz", "Stuff", "https://www.stuff.co.nz/rss", "en", ["NZ"], 1)
F("islands-business", "Islands Business", "https://islandsbusiness.com/feed/", "en", [], 2, "regional", regions=["Oceania"])

# ── North America & Caribbean ─────────────────────────────────────────────────
F("wapo-national", "The Washington Post", "https://feeds.washingtonpost.com/rss/national", "en", ["US"], 1, global_home=True)
F("pbs", "PBS NewsHour", "https://www.pbs.org/newshour/feeds/rss/headlines", "en", ["US"], 1)
F("abcnews", "ABC News", "https://abcnews.go.com/abcnews/topstories", "en", ["US"], 1, global_home=True)
F("nbcnews", "NBC News", "https://feeds.nbcnews.com/nbcnews/public/news", "en", ["US"], 1)
F("politico", "Politico", "https://rss.politico.com/politics-news.xml", "en", ["US"], 1, category="politics")
F("thehill", "The Hill", "https://thehill.com/feed/", "en", ["US"], 1)
F("vox", "Vox", "https://www.vox.com/rss/index.xml", "en", ["US"], 1)
F("texastribune", "The Texas Tribune", "https://www.texastribune.org/feeds/main/", "en", ["US"], 1)
F("cbc-top", "CBC News", "https://www.cbc.ca/webfeed/rss/rss-topstories", "en", ["CA"], 1, global_home=True)
F("cbc-world", "CBC News", "https://www.cbc.ca/webfeed/rss/rss-world", "en", ["CA"], 1)
F("globe-mail", "The Globe and Mail", "https://www.theglobeandmail.com/arc/outboundfeeds/rss/?outputType=xml", "en", ["CA"], 1)
F("ledevoir", "Le Devoir", "https://www.ledevoir.com/rss/manchettes.xml", "fr", ["CA"], 1)
F("mexiconewsdaily", "Mexico News Daily", "https://mexiconewsdaily.com/feed/", "en", ["MX"], 2)
F("expansion-mx", "Expansión", "https://expansion.mx/rss", "es", ["MX"], 1)
F("prensalibre", "Prensa Libre", "https://www.prensalibre.com/feed/", "es", ["GT"], 1)
F("nacion-cr", "La Nación", "https://www.nacion.com/rss/", "es", ["CR"], 1)
F("gleaner", "Jamaica Gleaner", "https://jamaica-gleaner.com/feed/rss.xml", "en", ["JM"], 1)
F("dominicantoday", "Dominican Today", "https://dominicantoday.com/feed/", "en", ["DO"], 2)
F("14ymedio", "14ymedio", "https://www.14ymedio.com/rss/", "es", ["CU"], 2)
F("oncubanews", "OnCuba News", "https://oncubanews.com/feed/", "es", ["CU"], 2)

# ── South America ─────────────────────────────────────────────────────────────
F("g1", "G1", "https://g1.globo.com/rss/g1/", "pt", ["BR"], 1, global_home=True)
F("clarin", "Clarín", "https://www.clarin.com/rss/lo-ultimo/", "es", ["AR"], 1)
F("lanacion-ar", "La Nación", "https://www.lanacion.com.ar/arc/outboundfeeds/rss/?outputType=xml", "es", ["AR"], 1)
F("perfil", "Perfil", "https://www.perfil.com/feed", "es", ["AR"], 2)
F("elespectador", "El Espectador", "https://www.elespectador.com/feed/", "es", ["CO"], 1)
F("lasillavacia", "La Silla Vacía", "https://www.lasillavacia.com/feed/", "es", ["CO"], 2)
F("rpp", "RPP Noticias", "https://rpp.pe/feed", "es", ["PE"], 1)
F("elnacional-ve", "El Nacional", "https://www.elnacional.com/feed/", "es", ["VE"], 1)
F("talcual", "TalCual", "https://talcualdigital.com/feed/", "es", ["VE"], 2)
F("runrun", "Runrun.es", "https://runrun.es/feed/", "es", ["VE"], 2)
F("eluniverso", "El Universo", "https://www.eluniverso.com/arc/outboundfeeds/rss/?outputType=xml", "es", ["EC"], 1)
F("elcomercio-ec", "El Comercio", "https://www.elcomercio.com/feed/", "es", ["EC"], 2)
F("elpais-uy", "El País", "https://www.elpais.com.uy/rss/", "es", ["UY"], 1)


def main():
    # Deduplicate by URL (first entry wins) and verify against the tested list.
    seen = set()
    unique = []
    for f in FEEDS:
        if f["url"] in seen:
            print("duplicate url skipped:", f["id"], f["url"])
            continue
        seen.add(f["url"])
        unique.append(f)
    ids = [f["id"] for f in unique]
    assert len(ids) == len(set(ids)), "duplicate feed ids"
    if WORKING.exists():
        working = {line.strip() for line in WORKING.read_text(encoding="utf-8").splitlines() if line.strip()}
        unknown = [f["url"] for f in unique if f["url"] not in working]
        missing = [u for u in working if u not in seen]
        if unknown:
            print("NOT IN VALIDATED LIST:", unknown)
        if missing:
            print(f"validated URLs not registered ({len(missing)}):", missing)
    OUT.write_text(json.dumps({"version": 1, "feeds": unique}, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"feeds.json: {len(unique)} feeds, {len(seen)} unique URLs")
    from collections import Counter
    print("by language:", dict(Counter(f["language"] for f in unique)))
    print("by scope:", dict(Counter(f["scope"] for f in unique)))


if __name__ == "__main__":
    main()
