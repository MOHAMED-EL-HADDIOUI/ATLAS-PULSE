"""Shared text, language and URL utilities (no external dependencies)."""
from __future__ import annotations

import hashlib
import html
import re
import unicodedata
from datetime import datetime, timezone
from difflib import SequenceMatcher
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

_TAG_RE = re.compile(r"<[^>]+>")
_SCRIPT_RE = re.compile(r"<(script|style|noscript)[^>]*>.*?</\1>", re.IGNORECASE | re.DOTALL)
_WS_RE = re.compile(r"\s+")
_NONWORD_RE = re.compile(r"[^\w\u0600-\u06FF]+", re.UNICODE)
_ZERO_WIDTH_RE = re.compile(r"[\u200b-\u200f\u202a-\u202e\u2060\ufeff]")
_ARABIC_DIACRITICS_RE = re.compile(r"[\u0610-\u061a\u064b-\u065f\u0670\u06d6-\u06ed\u0640]")
_ARABIC_SCRIPT_RE = re.compile(r"[\u0600-\u06FF\u0750-\u077F]")
_LATIN_RE = re.compile(r"[A-Za-zÀ-ÿ]")

_ARABIC_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789")

_STOPWORDS = {
    # English
    "the", "a", "an", "and", "or", "of", "to", "in", "on", "at", "for", "from", "by", "with", "as", "is", "are",
    "was", "were", "be", "been", "being", "it", "its", "this", "that", "these", "those", "after", "before", "over",
    "under", "into", "about", "than", "then", "but", "not", "no", "has", "have", "had", "will", "would", "could",
    "should", "says", "said", "say", "amid", "new", "more", "most", "up", "out", "off", "he", "she", "they", "his",
    "her", "their", "you", "we", "our", "who", "what", "when", "where", "why", "how", "can", "may", "also", "just",
    # French
    "le", "la", "les", "un", "une", "des", "de", "du", "au", "aux", "et", "ou", "en", "dans", "sur", "pour", "par",
    "avec", "sans", "est", "sont", "été", "être", "ce", "cet", "cette", "ces", "qui", "que", "quoi", "dont", "où",
    "après", "avant", "plus", "moins", "mais", "pas", "ne", "se", "sa", "son", "ses", "leur", "leurs", "il", "elle",
    "ils", "elles", "nous", "vous", "je", "au", "aux", "l", "d", "s", "n", "y", "à", "a", "chez", "entre", "vers",
    "selon", "annonce", "affirme", "déclare", "fait", "faire", "nouveau", "nouvelle", "nouveaux",
    # Arabic
    "في", "من", "على", "إلى", "الى", "عن", "مع", "هذا", "هذه", "ذلك", "التي", "الذي", "الذين", "أن", "ان", "إن",
    "كان", "كانت", "يكون", "هو", "هي", "هم", "كما", "بعد", "قبل", "حول", "خلال", "بين", "ضد", "عند", "لدى", "أو",
    "او", "ثم", "كل", "بعض", "قد", "لقد", "لم", "لن", "لا", "ما", "ماذا", "حيث", "منذ", "حتى", "وفق", "قال", "قالت",
    "أعلن", "اعلن", "أفاد", "افاد", "الجديد", "جديد",
    # Arabic generic words that collide with short place names (e.g. صور = images / Tyre)
    "صور", "صورة", "بيت", "دار", "باب", "سوق", "قصر", "برج", "عين", "راس", "واد", "جبل", "بحر", "نهر",
    "مدينه", "قريه", "شمال", "جنوب", "شرق", "غرب", "وسط", "جديده", "كبيره", "صغيره", "عامه", "سلام", "نور",
    "امل", "حياه", "حب", "حق", "عدل", "عداله", "ثوره", "جيش", "حرب", "قانون", "مجلس", "حكومه", "شعب", "وطن",
    "وطني", "دولي", "عالمي", "عربي", "اسلامي", "مسيحيه", "يهوديه", "قديم", "قديمه", "اول", "اخير", "ثاني",
    "ثالث", "رابع", "خامس", "سادس", "سابع", "ثامن", "تاسع", "عاشر", "مليون", "مليار", "الف", "نسبه", "مئويه",
    "اليوم", "امس", "غدا", "الان", "هنا", "هناك", "فوق", "تحت", "امام", "خلف", "بين", "حول", "ضد", "مع", "من",
    "الى", "على", "في", "عن", "هذا", "هذه", "ذلك", "تلك", "التي", "الذي", "الذين", "ما", "ماذا", "من", "لماذا",
    "كيف", "متى", "اين", "هل", "نعم", "لا", "كل", "بعض", "اكثر", "اقل", "جدا", "ايضا", "لكن", "لكن", "او", "و",
}

# Common words / first names that collide with city names. They only resolve as
# places when the original text capitalises them or the query context anchors them.
SOFT_BLOCKED_PLACE_ALIASES = {
    # Common words / adjectives that collide with real city names. They only resolve
    # as places when clearly used as a proper noun and anchored by a locative phrase
    # or matching country context ("in Sale", "Alexandria, Egypt").
    "sale", "nice", "orange", "reading", "mobile", "union", "hit", "set", "met", "put", "won", "top", "end",
    "can", "veto", "vote", "votes", "sur", "par", "pour", "avec", "sans", "les", "des", "une", "aux", "est", "pas",
    "que", "qui", "plus", "moins", "bien", "oui", "non", "ici", "but", "fin", "cas", "car", "mot", "art", "rue", "liberty", "victory", "hope", "general",
    "independence", "progress", "industry", "commerce", "university", "college", "hospital", "hotel",
    "palace", "garden", "gardens", "park", "river", "lake", "springs", "heights", "valley", "harbor",
    "harbour", "bridge", "station", "market", "airport", "port", "camp", "center", "centre", "central",
    "north", "south", "east", "west", "new", "old", "upper", "lower", "middle", "grand", "great", "little",
    "mount", "point", "bay", "beach", "city", "town", "village", "state", "capital", "federal", "national",
    "international", "royal", "king", "prince", "princess", "queen", "saint", "sainte", "san", "santa", "sao",
    "bank", "banks", "market", "markets", "stock", "stocks", "court", "courts", "police", "minister", "ministry",
    "government", "parliament", "president", "election", "elections", "party", "vote", "law", "border", "coast",
    "island", "islands", "field", "fields", "forest", "desert", "water", "food", "power", "energy", "oil", "gas",
    "security", "defense", "defence", "forces", "peace", "crisis", "summit", "talks", "deal", "trade", "media",
    "press", "news", "today", "latest", "breaking", "update", "updates", "report", "reports", "analysis", "opinion",
    "video", "photos", "live", "watch", "explained", "exclusive", "interview", "editorial", "column", "world",
    "global", "region", "province", "county", "district", "zone", "area", "sector", "office", "agency", "council",
    "monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday", "january", "february", "march",
    "april", "may", "june", "july", "august", "september", "october", "november", "december",
    # French collisions
    "salut", "marine", "renaissance", "actualite", "actualites", "aujourd", "hui", "derniere", "dernier", "info",
    "infos", "journal", "direct", "politique", "economie", "sante", "climat", "meteo", "culture", "technologie",
    "science", "education", "voyage", "energie", "securite", "defense", "militaire", "gouvernement", "ministre",
    "president", "parlement", "election", "elections", "parti", "tribunal", "police", "lundi", "mardi", "mercredi",
    "jeudi", "vendredi", "samedi", "dimanche", "janvier", "fevrier", "mars", "avril", "mai", "juin", "juillet",
    "aout", "septembre", "octobre", "novembre", "decembre",
}

_TRACKING_PARAMS = {
    "utm_source", "utm_medium", "utm_campaign", "utm_term", "utm_content", "utm_id", "utm_name",
    "fbclid", "gclid", "dclid", "msclkid", "mc_cid", "mc_eid", "igshid", "ref", "ref_src", "ref_url",
    "cmpid", "ocid", "smid", "partner", "output", "outputtype", "at_medium", "at_campaign",
}

_FRENCH_HINTS = {
    "le", "la", "les", "des", "du", "au", "aux", "et", "est", "dans", "pour", "avec", "sur", "une", "qui",
    "que", "pas", "plus", "selon", "après", "entre", "gouvernement", "politique", "actualités", "actualite",
    "aujourd", "hui", "français", "française", "président", "ministre", "sécurité", "monde", "face", "vers",
    "cette", "ces", "leur", "leurs", "nous", "vous", "être", "ont", "sont", "été", "aussi", "mais", "comme",
}
_ENGLISH_HINTS = {
    "the", "and", "of", "to", "in", "is", "for", "on", "with", "as", "that", "this", "from", "at", "by",
    "are", "was", "were", "says", "said", "after", "over", "will", "has", "have", "new", "news", "today",
    "what", "latest", "top", "show", "find", "major", "world", "government", "president", "minister",
    "security", "police", "against", "about", "into", "amid", "its", "his", "her", "their", "not", "but",
}
_ARABIC_QUERY_HINTS = {"أخبار", "اهم", "أهم", "اليوم", "الآن", "الان", "ماذا", "يحدث", "في", "عن", "أخبار", "عاجل", "آخر", "آخر", "أحداث", "سياسة", "اقتصاد"}


def strip_html(value: str | None) -> str:
    if not value:
        return ""
    text = _SCRIPT_RE.sub(" ", value)
    text = _TAG_RE.sub(" ", text)
    text = html.unescape(text)
    text = _ZERO_WIDTH_RE.sub("", text)
    return _WS_RE.sub(" ", text).strip()


def clean_text(value: str | None, max_len: int | None = None) -> str:
    text = strip_html(value)
    if max_len and len(text) > max_len:
        text = text[: max_len - 1].rsplit(" ", 1)[0].rstrip(",;:.") + "…"
    return text


def _strip_accents(text: str) -> str:
    decomposed = unicodedata.normalize("NFKD", text)
    return "".join(ch for ch in decomposed if unicodedata.category(ch) != "Mn")


def normalize_arabic(text: str) -> str:
    text = _ARABIC_DIACRITICS_RE.sub("", text)
    text = text.translate(_ARABIC_DIGITS)
    text = re.sub("[أإآٱٲٳ]", "ا", text)
    text = re.sub("[ىیۍې]", "ي", text)
    text = re.sub("[ةۀ]", "ه", text)
    text = re.sub("[ؤ]", "و", text)
    text = re.sub("[ئ]", "ي", text)
    text = text.replace("ک", "ك").replace("گ", "ك").replace("پ", "ب").replace("چ", "ج").replace("ژ", "ز").replace("ڤ", "ف")
    return text


def normalize_match(text: str | None) -> str:
    """Loose normalisation used for gazetteer / keyword lookup."""
    if not text:
        return ""
    text = strip_html(text).lower()
    text = normalize_arabic(text)
    text = _strip_accents(text)
    text = text.replace("’", "'").replace("`", "'").replace("،", " ").replace("؛", " ").replace("؟", " ")
    text = text.replace("«", " ").replace("»", " ").replace("…", " ")
    text = _NONWORD_RE.sub(" ", text)
    return _WS_RE.sub(" ", text).strip()


def tokenize(text: str | None) -> list[str]:
    norm = normalize_match(text)
    return norm.split() if norm else []


def arabic_prefix_variants(token: str) -> list[str]:
    """Return token variants with common Arabic proclitics removed (بالدار -> الدار)."""
    if len(token) < 5 or not _ARABIC_SCRIPT_RE.search(token):
        return []
    variants: list[str] = []
    for prefix in ("وال", "بال", "فال", "كال", "لل", "ال", "و", "ف", "ب", "ل", "ك"):
        if token.startswith(prefix) and len(token) - len(prefix) >= 4:
            rest = token[len(prefix):]
            if prefix == "لل":
                rest = "ال" + rest
            variants.append(rest)
    return variants


def keyword_pattern(keyword_norm: str) -> re.Pattern[str]:
    tokens = keyword_norm.split()
    body = r"\s+".join(re.escape(t) for t in tokens)
    return re.compile(rf"(?<!\w){body}(?!\w)", re.UNICODE)


def count_keyword(norm_text: str, keyword_norm: str) -> int:
    if not keyword_norm or not norm_text:
        return 0
    return len(keyword_pattern(keyword_norm).findall(norm_text))


def detect_language(text: str | None) -> str:
    """Small heuristic for EN / FR / AR (extensible fallback to 'en')."""
    if not text:
        return "en"
    sample = strip_html(text)[:2000]
    letters = [ch for ch in sample if ch.isalpha()]
    if len(letters) >= 4:
        arabic = len(_ARABIC_SCRIPT_RE.findall(sample))
        if arabic / max(1, len(letters)) > 0.28:
            return "ar"
    lowered = sample.lower()
    words = set(re.findall(r"[a-zà-ÿ']+", _strip_accents(lowered) if False else lowered))
    # Accented characters strongly hint at French.
    accented_fr = len(re.findall(r"[àâçéèêëîïôùûüÿœ]", lowered))
    fr_score = accented_fr * 1.6 + len(words & _FRENCH_HINTS) * 1.0
    en_score = len(words & _ENGLISH_HINTS) * 1.0
    if fr_score > en_score + 0.4:
        return "fr"
    return "en"


def canonicalize_url(url: str | None) -> str:
    if not url:
        return ""
    url = url.strip()
    try:
        parts = urlsplit(url)
        scheme = (parts.scheme or "https").lower()
        if scheme not in ("http", "https"):
            return url
        host = (parts.hostname or "").lower()
        if host.startswith("www."):
            host = host[4:]
        if parts.port and not ((scheme == "http" and parts.port == 80) or (scheme == "https" and parts.port == 443)):
            host = f"{host}:{parts.port}"
        path = re.sub(r"/+", "/", parts.path or "/")
        if path != "/":
            path = path.rstrip("/")
        query_pairs = [(k, v) for k, v in parse_qsl(parts.query, keep_blank_values=True) if k.lower() not in _TRACKING_PARAMS]
        query = urlencode(sorted(query_pairs))
        return urlunsplit((scheme, host, path, query, ""))
    except Exception:
        return url


def domain_of(url: str | None) -> str:
    if not url:
        return ""
    try:
        host = (urlsplit(url).hostname or "").lower()
        return host[4:] if host.startswith("www.") else host
    except Exception:
        return ""


def source_name_from_domain(domain: str) -> str:
    if not domain:
        return "Unknown source"
    base = domain.lower().replace("www.", "")
    base = re.sub(r"\.(com|org|net|info|news|ma|fr|uk|co|io|tv|gov|edu|int|sy|eg|sa|ae|qa|lb|jo|dz|tn|ly|sd|ng|za|ke|in|pk|bd|sg|hk|jp|kr|au|nz|ca|mx|br|ar|cl|co|pe|ve|ec|bo|uy|cn|ru|ua|de|es|it|nl|be|ch|se|no|dk|fi|ie|pt|gr|tr|ir|iq|il|ps|ye|om|kw|bh|mr|ml|td|cm|sn|ci|gh|tz|zw|ug|et|so|cd|cg|ga|bj|tg|gn|sl|lr|gm|gw|ne|bf|dj|er|bi|rw|mz|ao|zm|mw|na|bw|ls|sz|mg|mu|sc|cv|st|gq|cf|mr)$", "", base)
    parts = re.split(r"[.\-]", base)
    if not parts:
        return domain
    return " ".join(p.capitalize() if p.isalpha() and len(p) > 2 else p.upper() for p in parts if p)


def slugify(text: str) -> str:
    norm = _strip_accents(normalize_arabic(text or "")).lower()
    norm = re.sub(r"[^a-z0-9]+", "-", norm).strip("-")
    if norm:
        return norm[:64]
    digest = hashlib.sha1((text or "").encode("utf-8")).hexdigest()[:10]
    return f"x-{digest}"


def stable_id(*parts: str, length: int = 24) -> str:
    raw = "|".join(p or "" for p in parts)
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()[:length]


def token_set(text: str, keep_stopwords: bool = False) -> set[str]:
    tokens = tokenize(text)
    if keep_stopwords:
        return set(tokens)
    return {t for t in tokens if len(t) > 1 and t not in _STOPWORDS}


def title_tokens(title: str) -> set[str]:
    # Drop trailing publisher suffix (" - BBC News", " | Reuters").
    cleaned = re.split(r"\s+[|\-–—]\s+", title or "")[0]
    return token_set(cleaned)


def jaccard(a: set[str], b: set[str]) -> float:
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


def title_similarity(a: str, b: str) -> float:
    ta, tb = title_tokens(a), title_tokens(b)
    if not ta or not tb:
        return 0.0
    jac = jaccard(ta, tb)
    overlap = len(ta & tb) / min(len(ta), len(tb))
    seq = SequenceMatcher(None, " ".join(sorted(ta)), " ".join(sorted(tb))).ratio()
    return max(jac, seq * 0.96, overlap * 0.9)


def truncate(text: str | None, max_len: int, ellipsis: str = "…") -> str:
    text = (text or "").strip()
    if len(text) <= max_len:
        return text
    cut = text[: max_len - len(ellipsis)].rsplit(" ", 1)[0].rstrip(",;:.")
    return cut + ellipsis


_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?؟।])\s+|\n+|\s+[•·]\s+|\s+[–—]\s+(?=[A-ZÀ-Ý\u0600-\u06FF])")


def split_sentences(text: str | None, min_len: int = 20, max_sentences: int = 6) -> list[str]:
    clean = clean_text(text)
    if not clean:
        return []
    parts = [p.strip() for p in _SENTENCE_SPLIT_RE.split(clean) if p and p.strip()]
    out: list[str] = []
    for part in parts:
        if len(part) >= min_len:
            # Avoid sentence pieces that are just publisher suffixes.
            if len(part.split()) >= 4:
                out.append(part)
        if len(out) >= max_sentences:
            break
    return out


def summarize_extractive(text: str | None, max_len: int = 320, max_sentences: int = 2) -> str:
    sentences = split_sentences(text, min_len=25, max_sentences=max_sentences)
    if not sentences:
        return truncate(clean_text(text), max_len)
    result = ""
    for sentence in sentences:
        candidate = f"{result} {sentence}".strip()
        if len(candidate) > max_len and result:
            break
        result = candidate
    return truncate(result, max_len)


def ensure_utc(dt: datetime | str | None) -> datetime | None:
    if dt is None:
        return None
    if isinstance(dt, str):
        dt = parse_iso_datetime(dt)
        if dt is None:
            return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def iso_utc(dt: datetime | str | None) -> str | None:
    if isinstance(dt, str):
        parsed = parse_iso_datetime(dt)
        dt = parsed
    dt = ensure_utc(dt)
    return dt.isoformat().replace("+00:00", "Z") if dt else None


def parse_iso_datetime(value: str | datetime | None) -> datetime | None:
    if not value:
        return None
    if isinstance(value, datetime):
        return ensure_utc(value)
    if not isinstance(value, str):
        return None
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
        return ensure_utc(dt)
    except Exception:
        return None


def extract_numbers(text: str) -> set[str]:
    return {m for m in re.findall(r"\b\d{1,4}(?:[.,]\d+)?\b", text or "") if len(m) >= 2}
