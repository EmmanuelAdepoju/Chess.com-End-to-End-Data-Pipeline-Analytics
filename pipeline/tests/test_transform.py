import copy

import duckdb
import pytest

from chess_pipeline import (
    build_dim_date,
    build_dim_openings,
    build_dim_results,
    build_fact_games,
)
from chess_pipeline.storage import connect, fact_glob, write_fact_games

USER = "rhythmbear1"
TZ = "Africa/Lagos"


@pytest.fixture(scope="module")
def fact(sample_games):
    return build_fact_games(sample_games, USER, TZ, 2024, 1)


@pytest.fixture(scope="module")
def con(fact):
    c = duckdb.connect()
    c.register("fact", fact)
    c.register("dim_results", build_dim_results())
    c.register("dim_openings", build_dim_openings())
    c.register("dim_date", build_dim_date())
    return c


def test_one_row_per_game_for_the_user(fact, sample_games):
    assert fact.num_rows == len(sample_games) == 514


def test_username_is_case_insensitive(sample_games):
    assert build_fact_games(sample_games, "RhythmBear1", TZ, 2024, 1).num_rows == 514


def test_other_users_games_are_excluded(sample_games):
    assert build_fact_games(sample_games, "someone_else", TZ, 2024, 1).num_rows == 0


def test_timeouts_and_abandons_count_as_losses(con):
    rows = dict(con.sql("""
        SELECT r.outcome, count(*) FROM fact f
        JOIN dim_results r USING (result_code) GROUP BY 1
    """).fetchall())
    # The Airflow mapping gave 388 / 112 / 14 on this same month.
    assert rows == {"win": 271, "loss": 239, "draw": 4}


def test_every_foreign_key_resolves(con):
    missing = con.sql("""
        SELECT
            count(*) FILTER (WHERE r.result_code IS NULL),
            count(*) FILTER (WHERE o.opening_id  IS NULL),
            count(*) FILTER (WHERE d.date_key    IS NULL)
        FROM fact f
        LEFT JOIN dim_results  r ON f.result_code = r.result_code
        LEFT JOIN dim_openings o ON f.opening_id  = o.opening_id
        LEFT JOIN dim_date     d ON f.date_key    = d.date_key
    """).fetchall()[0]
    assert missing == (0, 0, 0)


def test_local_time_uses_the_users_timezone(con):
    # First game ended 18:41:16 UTC; Lagos is UTC+1.
    local = con.sql("SELECT min(end_time_local) FROM fact").fetchall()[0][0]
    assert local.isoformat() == "2024-01-01T19:41:16"


def test_clock_and_duration_from_pgn(con):
    row = con.sql("""
        SELECT color, duration_secs, clock_left_secs, opponent_clock_left_secs
        FROM fact WHERE game_url = 'https://www.chess.com/game/live/97873251101'
    """).fetchall()[0]
    assert row == ("black", 245, 50.1, 3.0)


def test_both_subscribers_get_their_own_row(sample_games):
    # The first game was against restlessbuddha. If they subscribed too,
    # the game lands once per player with no key collision.
    game = [sample_games[0]]
    both = duckdb.connect()
    a = build_fact_games(game, USER, TZ, 2024, 1)
    b = build_fact_games(game, "restlessbuddha", "UTC", 2024, 1)
    rows = both.sql("""
        SELECT game_url, username, color FROM a UNION ALL
        SELECT game_url, username, color FROM b ORDER BY username
    """).fetchall()
    assert [(r[1], r[2]) for r in rows] == [("restlessbuddha", "white"), ("rhythmbear1", "black")]


def test_variants_are_dropped(sample_games):
    games = copy.deepcopy(sample_games[:3])
    games[0]["rules"] = "chess960"
    assert build_fact_games(games, USER, TZ, 2024, 1).num_rows == 2


def test_rewriting_a_month_replaces_it(fact, tmp_path):
    root = str(tmp_path)
    c = connect(root)
    paths = write_fact_games(c, fact, root)
    write_fact_games(c, fact, root)  # weekly job re-fetches the current month
    # 4 games in this archive ended on 1 Feb UTC; they must stay in the January file.
    assert paths == [f"{root}/gold/fact_games/user=rhythmbear1/year=2024/month=01/games.parquet"]
    assert c.sql(f"SELECT count(*) FROM '{fact_glob(root, USER)}'").fetchall()[0][0] == 514


def test_read_fact_games_round_trip(fact, tmp_path):
    from chess_pipeline.storage import read_fact_games

    root = str(tmp_path)
    assert read_fact_games(USER, root) is None
    write_fact_games(connect(root), fact, root)
    back = read_fact_games(USER, root)
    assert back.num_rows == fact.num_rows
    assert back.schema.names == fact.schema.names  # no extra hive columns
    assert read_fact_games("someone-else", root) is None
