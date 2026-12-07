"""Live GCS round trip. Opt-in: GCS_TEST_ROOT=gs://<bucket> python -m pytest tests/test_storage_gcs.py

Uses Application Default Credentials and a throwaway user= folder, removed afterwards.
"""

import os
import uuid

import pytest

from chess_pipeline import build_fact_games
from chess_pipeline.storage import _fs, connect, read_fact_games, write_fact_games

ROOT = os.environ.get("GCS_TEST_ROOT")
pytestmark = pytest.mark.skipif(not ROOT, reason="set GCS_TEST_ROOT=gs://<bucket> to run")


def test_gcs_write_read_overwrite(sample_games):
    user = f"zz-test-{uuid.uuid4().hex[:8]}"
    games = [dict(g) for g in sample_games[:20]]
    for g in games:  # make the sample games belong to the throwaway user
        for side in ("white", "black"):
            if g[side]["username"].lower() == "rhythmbear1":
                g[side] = {**g[side], "username": user}
    fact = build_fact_games(games, user, "UTC", 2024, 1)
    fs, base = _fs(ROOT)
    try:
        paths = write_fact_games(connect(ROOT), fact, ROOT)
        assert paths == [f"{ROOT}/gold/fact_games/user={user}/year=2024/month=01/games.parquet"]
        write_fact_games(connect(ROOT), fact, ROOT)  # overwrite, not append
        back = read_fact_games(user, ROOT)
        assert back.num_rows == fact.num_rows == 20
    finally:
        fs.delete_dir_contents(f"{base}/gold/fact_games/user={user}", missing_dir_ok=True)
    assert read_fact_games(user, ROOT) is None
