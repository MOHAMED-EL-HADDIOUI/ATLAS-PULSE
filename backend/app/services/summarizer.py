"""Deterministic extractive summaries, AI-synthesis shaping and metadata briefs."""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from ..text import clean_text, iso_utc, normalize_match, summarize_extractive, truncate
from .ranking import PRECISION_LABEL

DISCLAIMER_EXTRACTIVE = (
    "No AI model was configured for this summary. It contains verbatim excerpts supplied by the publisher feed; "
    "the platform-analysis notes are generated from retrieval metadata, not from the article text."
)
DISCLAIMER_AI = (
    "AI-generated synthesis of the retrieved source excerpts. Reported facts and AI inference are separated; "
    "an AI summary is not independent verification."
)


def build_extractive_summary(story: dict[str, Any], members: list[dict[str, Any]], parsed: dict[str, Any]) -> dict[str, Any]:
    # Order sources: primary first, then tier and presence of an excerpt.
    ordered = sorted(
        members,
        key=lambda m: (
            0 if m.get("id") == story.get("primary_article_id") else 1,
            -(7 - int(m.get("source_tier") or 3)),
            0 if m.get("summary") else 1,
            m.get("published_at") or "",
        ),
    )
    excerpts: list[tuple[str, str]] = []
    seen_norm: set[str] = set()
    for m in ordered:
        ex = clean_text(m.get("summary") or "")
        if len(ex) < 25:
            continue
        norm = normalize_match(ex)[:180]
        if norm in seen_norm:
            continue
        seen_norm.add(norm)
        excerpts.append((ex, m.get("source_name") or "source"))
        if len(excerpts) >= 3:
            break
    generated_at = iso_utc(datetime.now(timezone.utc))
    if not excerpts:
        return {
            "neutral_summary": None,
            "reported_facts": [],
            "inferred_context": _metadata_context(story, members, parsed),
            "method": "headline_only",
            "model": None,
            "generated_at": generated_at,
            "labels": {
                "reported_facts": "No excerpt was provided by the retrieved feeds; open the original article for the publisher's text.",
                "inferred_context": "Platform metadata analysis — not reported facts",
            },
            "disclaimer": DISCLAIMER_EXTRACTIVE,
        }
    primary_excerpt = excerpts[0][0]
    neutral = summarize_extractive(primary_excerpt, max_len=340, max_sentences=2)
    # Split primary excerpt into verbatim fact sentences.
    facts: list[str] = []
    from ..text import split_sentences

    for sentence in split_sentences(primary_excerpt, min_len=25, max_sentences=2):
        s = sentence.strip()
        if s and len(s) <= 320 and s not in facts:
            facts.append(s)
    if not facts:
        facts = [truncate(primary_excerpt, 300)]
    return {
        "neutral_summary": neutral,
        "reported_facts": facts[:2],
        "inferred_context": _metadata_context(story, members, parsed),
        "method": "extractive",
        "model": None,
        "generated_at": generated_at,
        "labels": {
            "reported_facts": "Verbatim excerpt from the publisher's feed description",
            "inferred_context": "Platform metadata analysis — not reported facts",
        },
        "disclaimer": DISCLAIMER_EXTRACTIVE,
    }


def _metadata_context(story: dict[str, Any], members: list[dict[str, Any]], parsed: dict[str, Any]) -> list[str]:
    notes: list[str] = []
    sources = story.get("independent_sources") or []
    n = len(sources)
    status = story.get("verification_status") or "unverified"
    if n <= 1:
        names = ", ".join(s.get("name", "") for s in sources[:1])
        notes.append(f"Single-source report from {names or story.get('source_name', 'one publisher')}; not independently corroborated in the retrieved coverage.")
    else:
        names = ", ".join(s.get("name", "") for s in sources[:4])
        notes.append(f"{n} independent publisher domains report a matching event ({names}). Corroboration in retrieval is not editorial confirmation of every claim.")
    loc = story.get("location")
    if loc:
        precision = PRECISION_LABEL.get(loc.get("precision", ""), loc.get("precision"))
        conf = int(round(float(loc.get("confidence") or 0) * 100))
        notes.append(f"Location resolved at {precision} precision: {loc.get('name')}, {loc.get('country_code')} ({conf}% geocoder confidence).")
    else:
        notes.append("Event location could not be established from the retrieved evidence; no map pin is shown.")
    notes.append(f"Verification label: {status.replace('_', ' ')} (based only on independent-source corroboration and official-source flags).")
    return notes[:3]


def build_ai_summary(story: dict[str, Any], llm_row: dict[str, Any], model: str) -> dict[str, Any]:
    generated_at = iso_utc(datetime.now(timezone.utc))
    return {
        "neutral_summary": clean_text(llm_row.get("neutral_summary") or "", max_len=700),
        "reported_facts": [clean_text(x, max_len=320) for x in (llm_row.get("reported_facts") or []) if clean_text(x)][:4],
        "inferred_context": [clean_text(x, max_len=320) for x in (llm_row.get("inferred_context") or []) if clean_text(x)][:3],
        "method": "llm",
        "model": model,
        "generated_at": generated_at,
        "labels": {
            "reported_facts": "Synthesized from the retrieved excerpts — check the original sources",
            "inferred_context": "AI inference / context — not stated as fact by the sources",
        },
        "disclaimer": DISCLAIMER_AI,
    }


def build_brief(
    *, stats: dict[str, Any], parsed: dict[str, Any], synthesis_method: str, model: str | None,
    providers_ok: int, providers_total: int, provider_errors: list[str], is_demo: bool,
) -> dict[str, Any]:
    generated_at = iso_utc(datetime.now(timezone.utc))
    total = stats.get("total_stories", 0)
    if total == 0:
        text = (
            f"No stories matched this query in the selected window ({parsed.get('date_start', '')[:10]} → {parsed.get('date_end', '')[:10]}). "
            "ATLAS PULSE did not invent or pad results. Try a wider time window, fewer category filters, or a different spelling."
        )
    else:
        top_locs = stats.get("top_locations") or []
        top_cats = stats.get("top_categories") or []
        loc_text = ", ".join(f"{l['name']} ({l['story_count']})" for l in top_locs[:3]) or "no specific location"
        cat_text = ", ".join(f"{c['name']} ({c['count']})" for c in top_cats[:3]) or "general news"
        corr = stats.get("corroborated_stories", 0)
        single = max(0, (stats.get("located_stories", 0) + stats.get("unlocated_stories", 0)) - corr)
        parts = [
            f"ATLAS PULSE retrieved {stats.get('raw_articles', 0)} articles across {providers_ok}/{providers_total} active providers and removed {stats.get('duplicates_removed', 0)} duplicates, leaving {stats.get('unique_articles', 0)} unique reports clustered into {total} stories.",
            f"{stats.get('located_stories', 0)} stories have an evidence-backed map location and {stats.get('unlocated_stories', 0)} remain unlocated.",
            f"Reporting clusters around {loc_text}; the leading topics are {cat_text}.",
            f"{corr} stories are corroborated by two or more independent publisher domains and {single} rely on a single source.",
        ]
        if provider_errors:
            parts.append("Partial provider issue: " + "; ".join(provider_errors[:2]) + ".")
        if synthesis_method == "llm":
            parts.append(f"Top story summaries were synthesized by {model}; this brief is assembled from retrieval metadata and those summaries.")
        else:
            parts.append("No AI model is configured: story summaries are verbatim publisher excerpts and this brief is generated from retrieval metadata, not generative text.")
        text = " ".join(parts)
    method = "metadata_summary"
    if is_demo:
        text = "DEMO MODE — sample records only, not live reporting. " + text
    return {
        "text": text,
        "method": method,
        "basis": "retrieval metadata + source excerpts" if synthesis_method != "llm" else "retrieval metadata + AI story summaries",
        "ai_used_for_story_summaries": synthesis_method == "llm",
        "model": model if synthesis_method == "llm" else None,
        "generated_at": generated_at,
        "is_demo": is_demo,
    }
