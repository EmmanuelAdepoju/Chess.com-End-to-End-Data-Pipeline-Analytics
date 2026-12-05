"""Chess.com client tests. No live calls: recorded fixtures replayed via MockTransport."""

import json
import threading
import time
from pathlib import Path

import httpx
import pytest

from chess_pipeline import build_fact_games
from chess_pipeline.extract import (
    Archive,
    ChessComClient,
    ChessComError,
    ChessComUnavailable,
    PlayerNotFound,
    months_for_year,
    normalise_username,
)

FIXTURES = Path(__file__).parent / "fixtures" / "chesscom"


def _load(name: str) -> dict:
    return json.loads((FIXTURES / f"{name}.json").read_text())


RECORDED = {f["url"]: f for f in map(_load, [p.stem for p in FIXTURES.glob("*.json")])}


def replay(request: httpx.Request) -> httpx.Response:
    """Serve recorded responses by URL; answer a matching If-None-Match with 304."""
    fixture = RECORDED.get(str(request.url))
    if fixture is None:
        return httpx.Response(599, json={"error": f"no fixture for {request.url}"})
    etag = fixture["headers"].get("etag")
    if etag and request.headers.get("if-none-match") == etag:
        return httpx.Response(304, headers={"etag": etag})
    return httpx.Response(fixture["status"], headers=fixture["headers"], json=fixture["body"])


def scripted(*responses, seen: list | None = None):
    """Transport returning the given responses (or raising exceptions) in order."""
    queue = list(responses)

    def handler(request: httpx.Request) -> httpx.Response:
        if seen is not None:
            seen.append(request)
        item = queue.pop(0)
        if isinstance(item, Exception):
            raise item
        return item

    return httpx.MockTransport(handler)


@pytest.fixture
def sleeps() -> list[float]:
    return []


@pytest.fixture
def client(sleeps):
    with ChessComClient(transport=httpx.MockTransport(replay), sleep=sleeps.append) as c:
        yield c


# ---------------------------------------------------------------- happy paths

def test_player_exists(client):
    assert client.player_exists("Rhythmbear1") is True
    assert client.player_exists("zz-no-such-user-xq9") is False


def test_archives_parsed_and_sorted(client):
    archives = client.archives("rhythmbear1")
    assert len(archives) == len(_load("archives_ok")["body"]["archives"])
    assert archives == sorted(archives)
    assert archives[0] == Archive(2020, 5, "https://api.chess.com/pub/player/rhythmbear1/games/2020/05")


def test_archives_unknown_user(client):
    with pytest.raises(PlayerNotFound):
        client.archives("zz-no-such-user-xq9")


def test_fetch_month_and_etag_revalidation(client):
    url = "https://api.chess.com/pub/player/rhythmbear1/games/2024/01"
    first = client.fetch_month(url)
    assert (first.archive.year, first.archive.month) == (2024, 1)
    assert len(first.games) == 3 and first.etag and not first.not_modified

    again = client.fetch_month(first.archive, etag=first.etag)
    assert again.not_modified and again.games is None and again.etag == first.etag


def test_fetched_month_feeds_the_transform(client):
    month = client.fetch_month("https://api.chess.com/pub/player/rhythmbear1/games/2024/01")
    fact = build_fact_games(month.games, "rhythmbear1", "Africa/Lagos", month.archive.year, month.archive.month)
    assert fact.num_rows == 3


# ---------------------------------------------------------------- months for a Wrapped year

def test_months_for_year_includes_neighbours(client):
    months = months_for_year(client.archives("rhythmbear1"), 2025)
    keys = [(a.year, a.month) for a in months]
    assert keys[0] == (2024, 12) and keys[-1] == (2026, 1)
    assert len(keys) == 14


def test_months_for_year_only_listed_months():
    # Gaps (months with no games) and months outside the window are skipped.
    listed = [(2019, 11), (2019, 12), (2020, 3), (2020, 7), (2021, 1), (2021, 2)]
    archives = [Archive(y, m, f"https://api.chess.com/pub/player/u/games/{y}/{m:02d}") for y, m in listed]
    keys = [(a.year, a.month) for a in months_for_year(archives, 2020)]
    assert keys == [(2019, 12), (2020, 3), (2020, 7), (2021, 1)]


# ---------------------------------------------------------------- headers and validation

def test_user_agent_carries_contact(monkeypatch):
    seen = []
    monkeypatch.setenv("CHESSCOM_CONTACT", "ops@example.com")
    with ChessComClient(transport=scripted(httpx.Response(200, json={}), seen=seen)) as c:
        c.player_exists("someone")
    assert seen[0].headers["user-agent"] == "chess-wrapped/1.0 (contact: ops@example.com)"


@pytest.mark.parametrize("bad", ["", "a b", "../etc", "x" * 51, "name?q=1"])
def test_rejects_bad_usernames(bad):
    with pytest.raises(ValueError):
        normalise_username(bad)


@pytest.mark.parametrize("url", [
    "https://evil.example/pub/player/x/games/2024/01",
    "https://api.chess.com/pub/player/x/games/archives",
    "http://api.chess.com/pub/player/x/games/2024/01",
])
def test_fetch_month_only_accepts_archive_urls(client, url):
    with pytest.raises(ValueError):
        client.fetch_month(url)


# ---------------------------------------------------------------- retries

def test_retries_429_honouring_retry_after(sleeps):
    transport = scripted(
        httpx.Response(429, headers={"retry-after": "3"}),
        httpx.Response(503),
        httpx.Response(200, json={"archives": []}),
    )
    with ChessComClient(transport=transport, sleep=sleeps.append, backoff_base=1.0) as c:
        assert c.archives("someone") == []
    assert sleeps[0] == 3.0
    assert 2.0 <= sleeps[1] <= 3.0  # attempt 1: base * 2 plus up to 50% jitter


def test_retries_network_errors(sleeps):
    transport = scripted(httpx.ConnectTimeout("slow"), httpx.Response(200, json={}))
    with ChessComClient(transport=transport, sleep=sleeps.append) as c:
        assert c.player_exists("someone")
    assert len(sleeps) == 1


def test_gives_up_after_max_retries(sleeps):
    seen = []
    transport = scripted(*[httpx.Response(503)] * 4, seen=seen)
    with ChessComClient(transport=transport, sleep=sleeps.append, max_retries=3) as c:
        with pytest.raises(ChessComUnavailable):
            c.archives("someone")
    assert len(seen) == 4 and len(sleeps) == 3


def test_other_errors_are_not_retried(sleeps):
    seen = []
    with ChessComClient(transport=scripted(httpx.Response(403), seen=seen), sleep=sleeps.append) as c:
        with pytest.raises(ChessComError) as err:
            c.archives("someone")
    assert not isinstance(err.value, (PlayerNotFound, ChessComUnavailable))
    assert len(seen) == 1 and sleeps == []


# ---------------------------------------------------------------- serial calls

def test_requests_never_overlap_across_threads():
    in_flight = 0
    peak = 0
    lock = threading.Lock()

    def slow(request: httpx.Request) -> httpx.Response:
        nonlocal in_flight, peak
        with lock:
            in_flight += 1
            peak = max(peak, in_flight)
        time.sleep(0.02)
        with lock:
            in_flight -= 1
        return httpx.Response(200, json={})

    clients = [ChessComClient(transport=httpx.MockTransport(slow)) for _ in range(4)]
    threads = [threading.Thread(target=c.player_exists, args=("someone",)) for c in clients for _ in range(3)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    for c in clients:
        c.close()
    assert peak == 1
