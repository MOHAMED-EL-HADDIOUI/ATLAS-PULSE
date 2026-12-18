"""Multilingual natural-language query understanding."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from app.services.query_parser import apply_date_window, parse_query


def test_top_news_today_in_morocco():
    p = parse_query("Give me the top news today in Morocco.")
    assert p["country"] == "MA"
    assert p["target_type"] == "country"
    assert p["date_range"] == "today"
    assert p["timezone"] == "Africa/Casablanca"
    assert p["sort"] == "importance"
    assert p["language"] == "auto"
    assert p["limit"] == 20


def test_city_query_with_now_window():
    p = parse_query("What's happening in Casablanca right now?")
    assert p["city"] == "Casablanca"
    assert p["country"] == "MA"
    assert p["target_type"] == "city"
    assert p["city_location"]["country_code"] == "MA"
    assert p["date_range"] == "now"
    assert p["is_breaking"] is True
    assert abs(p["city_location"]["latitude"] - 33.57) < 0.2
    assert abs(p["city_location"]["longitude"] - (-7.59)) < 0.2


def test_political_news_in_france():
    p = parse_query("Show me the latest political news in France.")
    assert p["country"] == "FR"
    assert "politics" in p["categories"]
    assert p["timezone"] == "Europe/Paris"


def test_region_queries():
    africa = parse_query("Find major events happening in Africa.")
    assert africa["region"] == "africa"
    assert africa["target_type"] == "region"
    assert africa["country"] is None
    me = parse_query("What happened today in the Middle East?")
    assert me["region"] == "middle-east"
    assert me["date_range"] == "today"


def test_global_breaking_query():
    p = parse_query("Show me breaking news around the world.")
    assert p["target_type"] == "global"
    assert p["is_global"] is True
    assert p["is_breaking"] is True
    assert p["date_range"] == "now"


def test_limit_and_custom_date():
    p = parse_query("Top 15 economy news in Japan this month")
    assert p["country"] == "JP"
    assert p["limit"] == 15
    assert p["date_range"] == "last_30_days"
    assert "economy" in p["categories"]


def test_french_query():
    p = parse_query("Actualités politiques en France aujourd'hui")
    assert p["country"] == "FR"
    assert p["output_language"] == "fr"
    assert p["date_range"] == "today"
    assert "politics" in p["categories"]
    p2 = parse_query("Quelles sont les dernières nouvelles à Casablanca ?")
    assert p2["city"] == "Casablanca"
    assert p2["target_type"] == "city"


def test_arabic_query():
    p = parse_query("أهم الأخبار اليوم في المغرب")
    assert p["country"] == "MA"
    assert p["output_language"] == "ar"
    assert p["date_range"] == "today"
    p2 = parse_query("آخر أخبار الرياض الآن")
    assert p2["city"] == "Riyadh"
    assert p2["country"] == "SA"
    assert p2["date_range"] == "now"


def test_today_window_respects_local_timezone():
    # 2026-06-15 23:30 UTC is already 2026-06-16 00:30 in Casablanca (UTC+1); because the
    # local day is younger than 3 hours the parser falls back to a rolling 24h window.
    fixed = datetime(2026, 6, 15, 23, 30, tzinfo=timezone.utc)
    p = parse_query("top news today in Morocco", now=fixed)
    assert p["timezone"] == "Africa/Casablanca"
    assert p["date_range"] == "today"
    start = datetime.fromisoformat(p["date_start"].replace("Z", "+00:00"))
    end = datetime.fromisoformat(p["date_end"].replace("Z", "+00:00"))
    assert end == fixed
    assert timedelta(hours=23, minutes=55) <= (end - start) <= timedelta(hours=24, minutes=5)

    midday = datetime(2026, 6, 15, 12, 0, tzinfo=timezone.utc)
    p_mid = parse_query("top news today in Morocco", now=midday)
    start_mid = datetime.fromisoformat(p_mid["date_start"].replace("Z", "+00:00"))
    # Local calendar day starts at 00:00 in Casablanca = 23:00 UTC the previous day.
    assert start_mid == datetime(2026, 6, 14, 23, 0, tzinfo=timezone.utc)


def test_apply_date_window_recomputes_range():
    fixed = datetime(2026, 6, 15, 12, 0, tzinfo=timezone.utc)
    p = parse_query("top news today in Morocco", now=fixed)
    p2 = apply_date_window(p, "last_7_days", now=fixed)
    assert p2["date_range"] == "last_7_days"
    assert p2["date_start"] == "2026-06-08T12:00:00Z"
    assert p2["date_end"] == "2026-06-15T12:00:00Z"
