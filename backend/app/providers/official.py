"""Official and institutional feeds (government, UN, EU, national agencies).

Uses the same RSS/Atom parsing core as publisher feeds but only selects feeds
flagged `official` in the registry so they can be attributed distinctly.
"""
from __future__ import annotations

from typing import Any

from .rss import RssProvider


class OfficialFeedProvider(RssProvider):
    name = "official"
    label = "Official & institutional feeds"
    kind = "official"
    only_official = True

    @property
    def enabled(self) -> bool:
        return bool(self.settings.rss_enabled and self.settings.official_feeds_enabled)

    def describe(self) -> dict[str, Any]:
        from ..registry.feeds import all_feeds

        official = [f for f in all_feeds() if f.get("official")]
        d = super().describe()
        d.update({
            "description": "Primary-source feeds from governments, UN agencies, the EU and national news agencies. Treated as primary claims, not automatic verification.",
            "feeds_registered": len(official),
            "official_feed_names": [f["name"] for f in official][:20],
        })
        return d
