"""Shared pytest configuration: isolated demo-mode settings, temp database, no network."""
from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

import pytest

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

_TMP_DIR = tempfile.mkdtemp(prefix="atlas_pulse_tests_")
_DB_PATH = (Path(_TMP_DIR) / "test_atlas.db").as_posix()

os.environ.update(
    {
        "DEMO_MODE": "true",
        "DATABASE_URL": f"sqlite+aiosqlite:///{_DB_PATH}",
        "REDIS_URL": "",
        "LLM_BASE_URL": "",
        "LLM_API_KEY": "",
        "LLM_MODEL": "",
        "PREWARM_GLOBAL": "false",
        "ENRICH_ARTICLE_METADATA": "false",
        "GEOCODING_REMOTE_ENABLED": "false",
        "LOG_LEVEL": "WARNING",
    }
)


@pytest.fixture(scope="session")
def client():
    from fastapi.testclient import TestClient

    from app.main import app

    with TestClient(app) as test_client:
        yield test_client


def read_sse(client, url: str, max_events: int = 200) -> list[dict]:
    """Consume an SSE endpoint with the TestClient and return parsed events."""
    import json

    events: list[dict] = []
    event_name = "message"
    with client.stream("GET", url) as response:
        assert response.status_code == 200, response.text
        for line in response.iter_lines():
            if line.startswith("event:"):
                event_name = line.split(":", 1)[1].strip()
            elif line.startswith("data:"):
                raw = line.split(":", 1)[1].strip()
                try:
                    data = json.loads(raw)
                except Exception:
                    data = {"raw": raw}
                events.append({"event": event_name, "data": data})
                if event_name in ("search_completed", "search_error", "search_cancelled") or len(events) >= max_events:
                    break
    return events
