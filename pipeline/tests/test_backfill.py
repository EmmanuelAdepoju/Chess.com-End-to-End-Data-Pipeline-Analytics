import json
from datetime import date

import httpx
import pytest

from chess_pipeline.backfill import backfill_start, months_to_fetch, run_backfill
from chess_pipeline.extract import Archive, ChessComClient
from chess_pipeline.storage import read_fact_games


@pytest.mark.parametrize("signup, start", [
    (date(2026, 1, 1), date(2025, 1, 1)),
    (date(2026, 3, 31), date(2025, 1, 1)),
    (date(2026, 4, 1), date(2026, 1, 1)),
    (date(2026, 12, 6), date(2026, 1, 1)),
])
def test_backfill_start(signup, start):
    assert backfill_start(signup) == start


# ---------------------------------------------------------------- run_backfill

BASE = "https://api.chess.com/pub/player/rhythmbear1/games"


def _archive(y, m):
    return Archive(y, m, f"{BASE}/{y}/{m:02d}")


def test_months_to_fetch():
    archives = [_archive(2023, 12), _archive(2024, 1), _archive(2024, 3), _archive(2023, 6)]
    keys = [(a.year, a.month) for a in months_to_fetch(archives, date(2024, 1, 1))]
    assert keys == [(2024, 1), (2024, 3)]


def test_run_backfill_writes_one_partition_per_month(sample_games, tmp_path):
    # Two archive months: the real 2024-01 sample, and an empty 2024-02.
    def handler(request):
        url = str(request.url)
        if url.endswith("/archives"):
            return httpx.Response(200, json={"archives": [f"{BASE}/2023/12", f"{BASE}/2024/01", f"{BASE}/2024/02"]})
        if url.endswith("/2024/01"):
            return httpx.Response(200, json={"games": sample_games}, headers={"etag": 'W/"jan"'})
        if url.endswith("/2024/02"):
            return httpx.Response(200, json={"games": []}, headers={"etag": 'W/"feb"'})
        return httpx.Response(500)  # 2023/12 is before the start: must not be fetched

    client = ChessComClient(transport=httpx.MockTransport(handler), sleep=lambda _: None, max_retries=0)
    root = str(tmp_path)
    result = run_backfill(client, "rhythmbear1", "Africa/Lagos", date(2024, 1, 1), root)

    assert result.months == ["2024-01", "2024-02"] and result.games == 514
    assert result.last_archive == "2024-02" and result.last_archive_etag == 'W/"feb"'
    assert result.last_game_end_utc.startswith("2024-02-01")  # the 4 games that ended 1 Feb UTC
    assert read_fact_games("rhythmbear1", root).num_rows == 514
    json.dumps(result.watermark())  # storable in Firestore as is


def test_rerun_from_watermark_fetches_only_new(sample_games, tmp_path):
    # The weekly run: 2024-01 is stored, its ETag says unchanged (304);
    # 2024-02 is new. 2023-12 and older are never requested.
    seen = []

    def handler(request):
        url = str(request.url)
        seen.append((url.rsplit("/", 2)[-2:], request.headers.get("if-none-match")))
        if url.endswith("/archives"):
            return httpx.Response(200, json={"archives": [f"{BASE}/2023/12", f"{BASE}/2024/01", f"{BASE}/2024/02"]})
        if url.endswith("/2024/01"):
            return httpx.Response(304)
        if url.endswith("/2024/02"):
            return httpx.Response(200, json={"games": sample_games[:3]}, headers={"etag": 'W/"feb"'})
        return httpx.Response(500)

    client = ChessComClient(transport=httpx.MockTransport(handler), sleep=lambda _: None, max_retries=0)
    watermark = {"last_archive": "2024-01", "last_archive_etag": 'W/"jan"',
                 "last_game_end_utc": "2024-01-31T23:00:00+00:00"}
    result = run_backfill(client, "rhythmbear1", "Africa/Lagos", date(2023, 1, 1), str(tmp_path), watermark)

    assert seen[1:] == [(["2024", "01"], 'W/"jan"'), (["2024", "02"], None)]
    assert result.months == ["2024-02"] and result.games == 3
    assert result.last_archive == "2024-02" and result.last_archive_etag == 'W/"feb"'
    # The 3 games are from January; an older game never moves the watermark back.
    assert result.last_game_end_utc == "2024-01-31T23:00:00+00:00"
