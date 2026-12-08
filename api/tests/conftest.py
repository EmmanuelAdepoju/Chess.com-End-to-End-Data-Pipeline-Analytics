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

DATA = REPO_ROOT / "dev_files" / "Data"  # recorded 2024 archive months, 2024-MM/games.json
EXAMPLES = REPO_ROOT / "pipeline" / "contracts" / "examples"
BASE = "https://api.chess.com/pub/player"


class FakeChessCom:
    """rhythmbear1 has the recorded 2024 archive months in `months` (default: only
    January, the sample most tests count calls against); everyone else is unknown.
    Set months = (1, 2, 3, 4) to serve what contracts/examples/full.json is built from."""

    def __init__(self) -> None:
        self.calls: list[str] = []
        self.months: tuple[int, ...] = (1,)
        self.down = False

    def month_url(self, m: int) -> str:
        return f"{BASE}/rhythmbear1/games/2024/{m:02d}"

    def __call__(self, request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        self.calls.append(url)
        if self.down:
            return httpx.Response(503)
        if url == f"{BASE}/rhythmbear1":
            return httpx.Response(200, json={"username": "rhythmbear1"})
        if url == f"{BASE}/rhythmbear1/games/archives":
            return httpx.Response(200, json={"archives": [self.month_url(m) for m in self.months]})
        for m in self.months:
            if url == self.month_url(m):
                games = json.loads((DATA / f"2024-{m:02d}" / "games.json").read_text())
                return httpx.Response(200, json={"games": games}, headers={"etag": 'W/"x"'})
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
