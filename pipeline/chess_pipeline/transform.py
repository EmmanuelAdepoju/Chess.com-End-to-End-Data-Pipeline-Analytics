"""Turn raw Chess.com games into the star schema.

Same code path for both products:
  - Wrapped (non-subscriber): transform in memory, compute stats, save nothing.
  - Subscriber backfill + weekly job: transform, then write the fact partition.

Python parses the PGN (stage_games); DuckDB SQL does the modelling (fact_games.sql).
"""

from datetime import date, datetime, timezone
from pathlib import Path

import duckdb
import pyarrow as pa

from .openings import OpeningBook, default_book
from .pgn import numbered_moves, parse_pgn

SQL_DIR = Path(__file__).parent / "sql"

STAGED_SCHEMA = pa.schema([
    ("game_url", pa.string()),
    ("game_uuid", pa.string()),
    ("rules", pa.string()),
    ("rated", pa.bool_()),
    ("time_class", pa.string()),
    ("time_control", pa.string()),
    ("start_time_utc", pa.timestamp("s", tz="UTC")),
    ("end_time_utc", pa.timestamp("s", tz="UTC")),
    ("white_username", pa.string()),
    ("white_rating", pa.int32()),
    ("white_result", pa.string()),
    ("white_accuracy", pa.float64()),
    ("black_username", pa.string()),
    ("black_rating", pa.int32()),
    ("black_result", pa.string()),
    ("black_accuracy", pa.float64()),
    ("opening_id", pa.string()),
    ("eco", pa.string()),
    ("eco_url", pa.string()),
    ("full_moves", pa.int32()),
    ("white_clock_left", pa.float64()),
    ("black_clock_left", pa.float64()),
    ("final_fen", pa.string()),
    ("moves", pa.string()),
])


def _sql(name: str) -> str:
    return (SQL_DIR / name).read_text()


def stage_games(raw_games: list[dict], book: OpeningBook | None = None) -> pa.Table:
    """One neutral row per game (no 'me' vs 'opponent' yet)."""
    book = book or default_book()
    rows = []
    for g in raw_games:
        parsed = parse_pgn(g.get("pgn", ""))
        opening = book.match(parsed.moves)
        acc = g.get("accuracies") or {}
        rows.append({
            "game_url": g["url"],
            "game_uuid": g.get("uuid"),
            "rules": g.get("rules"),
            "rated": g.get("rated"),
            "time_class": g.get("time_class"),
            "time_control": g.get("time_control"),
            "start_time_utc": parsed.start_time_utc(),
            "end_time_utc": datetime.fromtimestamp(g["end_time"], tz=timezone.utc),
            "white_username": g["white"]["username"],
            "white_rating": g["white"].get("rating"),
            "white_result": g["white"].get("result"),
            "white_accuracy": acc.get("white"),
            "black_username": g["black"]["username"],
            "black_rating": g["black"].get("rating"),
            "black_result": g["black"].get("result"),
            "black_accuracy": acc.get("black"),
            "opening_id": opening.opening_id if opening else None,
            "eco": parsed.headers.get("ECO"),
            "eco_url": parsed.headers.get("ECOUrl"),
            "full_moves": parsed.full_moves,
            "white_clock_left": parsed.last_clock("white"),
            "black_clock_left": parsed.last_clock("black"),
            "final_fen": g.get("fen"),
            "moves": numbered_moves(parsed.moves),
        })
    return pa.Table.from_pylist(rows, schema=STAGED_SCHEMA)


def build_fact_games(
    raw_games: list[dict],
    username: str,
    tz: str,
    archive_year: int,
    archive_month: int,
    con: duckdb.DuckDBPyConnection | None = None,
    book: OpeningBook | None = None,
) -> pa.Table:
    """fact_games rows for one user from ONE Chess.com archive month.

    The archive month is passed in, not derived from the games, because archives
    don't follow UTC month boundaries. It's the partition key.
    """
    con = con or duckdb.connect()
    staged = stage_games(raw_games, book)
    con.register("staged_games", staged)
    try:
        params = {
            "username": username,
            "tz": tz,
            "archive_year": archive_year,
            "archive_month": archive_month,
        }
        return con.sql(_sql("fact_games.sql"), params=params).to_arrow_table()
    finally:
        con.unregister("staged_games")


# ---- Static dimensions: built once at deploy, never written by user jobs ----

def build_dim_openings(book: OpeningBook | None = None) -> pa.Table:
    book = book or default_book()
    return pa.Table.from_pylist([
        {
            "opening_id": o.opening_id,
            "eco": o.eco,
            "opening_name": o.name,
            "opening_family": o.family,
            "opening_variation": o.variation,
            "opening_moves": o.pgn,
            "plies": o.plies,
        }
        for o in book.openings
    ])


def build_dim_results(con: duckdb.DuckDBPyConnection | None = None) -> pa.Table:
    con = con or duckdb.connect()
    return con.sql(_sql("dim_results.sql")).to_arrow_table()


def build_dim_date(
    start: date = date(2007, 1, 1),  # Chess.com launched in 2007
    end: date = date(2035, 12, 31),
    con: duckdb.DuckDBPyConnection | None = None,
) -> pa.Table:
    con = con or duckdb.connect()
    return con.sql(
        _sql("dim_date.sql"), params={"start_date": start.isoformat(), "end_date": end.isoformat()}
    ).to_arrow_table()
