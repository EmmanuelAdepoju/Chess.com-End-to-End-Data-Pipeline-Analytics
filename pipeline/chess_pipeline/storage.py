"""Where the gold layer lives.

STORAGE_ROOT is a local folder in dev and gs://<bucket> in the cloud, so the
transform code never changes between environments.

Layout:
  <root>/gold/dim_openings.parquet
  <root>/gold/dim_results.parquet
  <root>/gold/dim_date.parquet
  <root>/gold/fact_games/user=<username>/year=<yyyy>/month=<mm>/games.parquet

Each user's job only writes under its own user= folder, and each write replaces
exactly one month file. So there is no read-union-dedup-rewrite of a shared fact
table, and signup backfills can't clash with the weekly job.

NOTE: only the local path is exercised so far. The gs:// branch is wired but
untested until the GCP setup step.
"""

import os
from pathlib import Path

import duckdb
import pyarrow as pa
import pyarrow.parquet as pq

STORAGE_ROOT = os.environ.get("STORAGE_ROOT", "./local_storage")


def _is_gcs(root: str) -> bool:
    return root.startswith("gs://")


def connect(root: str = STORAGE_ROOT) -> duckdb.DuckDBPyConnection:
    con = duckdb.connect()
    if _is_gcs(root):
        con.execute("INSTALL httpfs; LOAD httpfs;")
        con.execute(
            "CREATE SECRET gcs (TYPE gcs, KEY_ID $k, SECRET $s)",
            {"k": os.environ["GCS_HMAC_KEY_ID"], "s": os.environ["GCS_HMAC_SECRET"]},
        )
    return con


def fact_partition_path(root: str, username: str, year: int, month: int) -> str:
    return f"{root}/gold/fact_games/user={username.lower()}/year={year}/month={month:02d}/games.parquet"


def fact_glob(root: str, username: str | None = None) -> str:
    user = username.lower() if username else "*"
    return f"{root}/gold/fact_games/user={user}/*/*/games.parquet"


def _write(con: duckdb.DuckDBPyConnection, table: pa.Table, path: str) -> None:
    if _is_gcs(path):
        con.register("_to_write", table)
        try:
            con.execute(f"COPY _to_write TO '{path}' (FORMAT parquet)")
        finally:
            con.unregister("_to_write")
    else:
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        pq.write_table(table, path)


def write_fact_games(con: duckdb.DuckDBPyConnection, fact: pa.Table, root: str = STORAGE_ROOT) -> list[str]:
    """Write fact rows, one file per (user, archive month). Overwrites those months only."""
    written = []
    keys = con.execute(
        "SELECT DISTINCT username, archive_year, archive_month FROM fact ORDER BY 2, 3"
    ).fetchall()
    for username, year, month in keys:
        part = con.sql(
            "SELECT * FROM fact WHERE username = ? AND archive_year = ? AND archive_month = ?",
            params=[username, year, month],
        ).to_arrow_table()
        path = fact_partition_path(root, username, year, month)
        _write(con, part, path)
        written.append(path)
    return written


def write_dims(con: duckdb.DuckDBPyConnection, dims: dict[str, pa.Table], root: str = STORAGE_ROOT) -> None:
    for name, table in dims.items():
        _write(con, table, f"{root}/gold/{name}.parquet")
