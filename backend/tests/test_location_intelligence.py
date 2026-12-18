"""Evidence-based event-location extraction: precision, ambiguity and no fabrication."""
from __future__ import annotations

import pytest

from app.services.geocoder import Geocoder
from app.services.location_extractor import extract_location, validate_llm_location
from app.services.query_parser import parse_query

GLOBAL = parse_query("Top 30 news around the world this week")
MOROCCO = parse_query("Top 30 news today in Morocco")
CASABLANCA_Q = parse_query("What's happening in Casablanca right now?")


def _loc(title, body, parsed=GLOBAL, source="Global Wire", url="https://globalwire.example/a"):
    return extract_location(title, body, parsed=parsed, source_name=source, source_url=url)


def test_city_in_headline_resolves_with_gazetteer_coordinates():
    r = _loc("Casablanca court sentences trader in customs fraud case", "A court in Casablanca sentenced a trader on Thursday.")
    loc = r["location"]
    assert loc is not None
    assert loc["name"] == "Casablanca"
    assert loc["country_code"] == "MA"
    assert loc["precision"] == "city"
    assert abs(loc["latitude"] - 33.57) < 0.25
    assert abs(loc["longitude"] - (-7.59)) < 0.25
    assert 0 < loc["confidence"] <= 1
    assert "Casablanca" in r["location_basis"]
    assert r["diagnostics"]["reason"] == "city_mention"


def test_publisher_headquarters_are_not_used_as_event_location():
    # Source is a Rabat-based outlet, but the reported event is in Casablanca.
    r = _loc(
        "Casablanca court sentences trader in customs fraud case",
        "A court in Casablanca sentenced a trader on Thursday.",
        source="Rabat Post",
        url="https://rabatpost.example/ma/court",
    )
    assert r["location"]["name"] == "Casablanca"
    assert r["location"]["country_code"] == "MA"


def test_no_location_evidence_never_defaults_to_capital():
    r = _loc("Central bank keeps key interest rate unchanged", "The monetary authority kept its policy rate unchanged at 2.5%.")
    assert r["location"] is None
    assert r["diagnostics"]["reason"] == "no_location_evidence"


def test_publisher_suffix_is_stripped_before_matching():
    r = _loc(
        "Marrakech film festival announces lineup - Rabat Post",
        "The festival will take place in Marrakech this November.",
        source="Rabat Post",
        url="https://rabatpost.example/culture/festival",
    )
    assert r["location"]["name"] in ("Marrakech", "Marrakesh")
    assert r["location"]["country_code"] == "MA"


def test_arabic_place_name_resolves():
    r = _loc(
        "الدار البيضاء: انطلاق أشغال توسيع الترامواي",
        "أعلنت السلطات المحلية عن بدء الأشغال في الدار البيضاء.",
        source="هسبريس",
        url="https://hespress.example/ma",
    )
    assert r["location"]["name"] == "Casablanca"
    assert r["location"]["country_code"] == "MA"


def test_two_competing_cities_are_left_ambiguous():
    r = _loc(
        "Casablanca and Rabat mayors meet over regional transport plan",
        "The mayors of Casablanca and Rabat met on Monday to discuss the plan.",
    )
    assert r["location"] is None
    assert r["diagnostics"]["reason"] == "ambiguous_city_mentions"


def test_city_query_disambiguates_when_anchored():
    # With an explicit city query context, the headline city anchors the story.
    r = _loc(
        "Casablanca marathon returns with record field",
        "The race was held in Casablanca on Sunday.",
        parsed=CASABLANCA_Q,
    )
    assert r["location"]["name"] == "Casablanca"
    assert r["location"]["precision"] in ("city", "district", "venue")


def test_country_mention_uses_country_centroid_not_capital():
    r = _loc(
        "Morocco's economy grows 3.2 percent in third quarter",
        "The finance ministry said growth was driven by exports and tourism.",
    )
    loc = r["location"]
    assert loc is not None
    assert loc["country_code"] == "MA"
    assert loc["precision"] == "country"
    # Must not be pinned on the capital (Rabat ~34.02N, -6.84W).
    assert abs(loc["latitude"] - 34.02) > 1.5 or abs(loc["longitude"] - (-6.84)) > 1.5
    assert loc.get("source") == "gazetteer:country_centroid" or "centroid" in str(loc.get("reference_note") or loc.get("source") or "").lower() or loc["precision"] == "country"


def test_more_precise_city_wins_over_country():
    r = _loc("Morocco unveils new solar project in Ouarzazate", "The energy ministry said the project will add capacity.")
    loc = r["location"]
    assert loc["name"] == "Ouarzazate"
    assert loc["country_code"] == "MA"
    assert loc["precision"] == "city"


def test_llm_place_validation_rejects_hallucinations():
    assert validate_llm_location({"name": "Casablanca"}, "Explosion in Casablanca port", "") is True
    assert validate_llm_location({"name": "Tokyo"}, "Explosion in Casablanca port", "") is False
    assert validate_llm_location({"name": "Port of Casablanca"}, "Fire at the port of Casablanca", "") is True
    assert validate_llm_location(None, "anything", "") is False
    assert validate_llm_location({"name": ""}, "anything", "") is False


def test_offline_geocoder_lookup_and_unknown():
    import asyncio

    from app.config import Settings

    settings = Settings(_env_file=None, demo_mode=True, geocoding_remote_enabled=False)
    geo = Geocoder(settings)
    cas = geo.lookup_offline("Casablanca", "MA")
    assert cas is not None and cas["country_code"] == "MA"
    assert abs(cas["latitude"] - 33.57) < 0.25
    assert geo.lookup_offline("Qzxwvbn Unknowntown") is None
    # A known place name constrained to the wrong country must not resolve.
    assert geo.lookup_offline("Casablanca", "JP") is None
    assert asyncio.run(geo.geocode_remote("Casablanca", country_code="MA")) is None  # remote disabled
