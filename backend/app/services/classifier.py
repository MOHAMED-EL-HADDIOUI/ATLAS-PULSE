"""Deterministic, multilingual category classifier (no model required)."""
from __future__ import annotations

import re
from functools import lru_cache

from ..registry.catalog import CATEGORY_DEFS
from ..text import keyword_pattern, normalize_match


def _plural_pattern(norm: str) -> re.Pattern[str]:
    """Word-boundary keyword pattern tolerating a trailing plural s/es."""
    tokens = norm.split()
    parts = [r"\s+".join(re.escape(t) for t in tokens)]
    parts[0] = rf"(?<!\w){parts[0]}(?:s|es)?(?!\w)"
    return re.compile(parts[0], re.UNICODE)


@lru_cache(maxsize=1)
def _compiled() -> list[tuple[str, list[tuple[re.Pattern[str], float]]]]:
    out: list[tuple[str, list[tuple[re.Pattern[str], float]]]] = []
    for cat in CATEGORY_DEFS:
        if cat["key"] == "general":
            continue
        patterns: list[tuple[re.Pattern[str], float]] = []
        seen: set[str] = set()
        for kw in cat["keywords"]:
            norm = normalize_match(kw)
            if not norm or norm in seen:
                continue
            seen.add(norm)
            weight = 1.22 if " " in norm else 1.0
            patterns.append((_plural_pattern(norm), weight))
        out.append((cat["key"], patterns))
    return out


def classify_text(title: str | None, body: str | None = None, feed_focus: str | None = None) -> dict:
    """Return primary category, ranked tags and raw evidence scores."""
    norm_title = normalize_match(title or "")
    norm_body = normalize_match(body or "")
    scores: dict[str, float] = {}
    hits: dict[str, list[str]] = {}
    for key, patterns in _compiled():
        score = 0.0
        matched = 0
        for pattern, weight in patterns:
            t = len(pattern.findall(norm_title))
            b = len(pattern.findall(norm_body))
            if t or b:
                matched += 1
                score += (min(t, 2) * 2.1 + min(b, 3) * 0.85) * weight
        if matched:
            scores[key] = round(score, 3)
    if feed_focus and feed_focus in {c["key"] for c in CATEGORY_DEFS} and feed_focus != "general":
        scores[feed_focus] = round(scores.get(feed_focus, 0.0) + 1.15, 3)
    if not scores:
        return {"category": "general", "tags": [], "scores": {}}
    ordered = sorted(scores.items(), key=lambda kv: (-kv[1], kv[0]))
    top_key, top_score = ordered[0]
    if top_score < 1.1:
        return {"category": "general", "tags": [k for k, v in ordered[:2] if v >= 1.1], "scores": scores}
    tags = [top_key]
    for k, v in ordered[1:]:
        if len(tags) >= 3:
            break
        if v >= max(2.2, top_score * 0.52):
            tags.append(k)
    return {"category": top_key, "tags": tags, "scores": scores}


def matches_categories(article_category: str, article_tags: list[str] | None, requested: list[str] | None) -> bool:
    if not requested:
        return True
    wanted = set(requested)
    if article_category in wanted:
        return True
    return bool(wanted & set(article_tags or []))
