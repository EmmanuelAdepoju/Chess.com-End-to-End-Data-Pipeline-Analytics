import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import httpx
import pytest

API_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = API_DIR.parent
sys.path[:0] = [str(API_DIR), str(REPO_ROOT / "pipeline")]

from fastapi.testclient import TestClient  # noqa: E402

from app.cache import MemoryCache  # noqa: E402
from app.main import create_app  # noqa: E402
from app.wrapped import WrappedService  # noqa: E402
from chess_pipeline.extract import ChessComClient  # noqa: E402

SAMPLE = REPO_ROOT / "dev_files" / "Data" / "2024-01" / "games.json"
EXAMPLES = REPO_ROOT / "pipeline" / "contracts" / "examples"
BASE = "https://api.chess.com/pub/player"


class FakeChessCom:
    """rhythmbear1 has one archive month (the 2024-01 sample); everyone else is unknown."""

    def __init__(self) -> None:
        self.calls: list[str] = []
        self.games = json.loads(SAMPLE.read_text())
        self.down = False

    def __call__(self, request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        self.calls.append(url)
        if self.down:
            return httpx.Response(503)
        if url == f"{BASE}/rhythmbear1":
            return httpx.Response(200, json={"username": "rhythmbear1"})
        if url == f"{BASE}/rhythmbear1/games/archives":
            return httpx.Response(200, json={"archives": [f"{BASE}/rhythmbear1/games/2024/01"]})
        if url == f"{BASE}/rhythmbear1/games/2024/01":
            return httpx.Response(200, json={"games": self.games}, headers={"etag": 'W/"x"'})
        return httpx.Response(404, json={"code": 0, "message": "not found"})


class Clock:
    def __init__(self, now: datetime) -> None:
        self.now = now

    def __call__(self) -> datetime:
        return self.now


@pytest.fixture
def chesscom() -> FakeChessCom:
    return FakeChessCom()


@pytest.fixture
def clock() -> Clock:
    return Clock(datetime(2024, 6, 1, 12, 0, tzinfo=timezone.utc))


@pytest.fixture
def cache() -> MemoryCache:
    return MemoryCache()


@pytest.fixture
def service(chesscom, cache, clock) -> WrappedService:
    client = ChessComClient(transport=httpx.MockTransport(chesscom), sleep=lambda _: None, max_retries=2)
    return WrappedService(client, cache, clock=clock)


@pytest.fixture
def api(service) -> TestClient:
    return TestClient(create_app(service))


@pytest.fixture(scope="session")
def full_example() -> dict:
    return json.loads((EXAMPLES / "full.json").read_text())
