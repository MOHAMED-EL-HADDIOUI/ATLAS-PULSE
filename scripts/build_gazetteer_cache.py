"""Prebuild the Gazetteer lookup cache (gzip pickle) for fast backend startup."""
from __future__ import annotations

import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.registry.gazetteer import Gazetteer  # noqa: E402


def main() -> None:
    cache = Gazetteer._cache_file()
    if cache.exists():
        cache.unlink()
    started = time.time()
    gz = Gazetteer()
    gz.write_cache()
    print(f"gazetteer cache: {len(gz.cities)} cities, {len(gz.place_index)} aliases, "
          f"{cache.stat().st_size // 1024} KB in {time.time() - started:.1f}s")


if __name__ == "__main__":
    main()
