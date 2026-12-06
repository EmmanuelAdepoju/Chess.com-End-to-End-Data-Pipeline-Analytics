"""Where the gold layer lives.

STORAGE_ROOT is a local folder in dev and gs://<bucket> in the cloud, so the
transform code never changes between environments. Both go through a pyarrow
filesystem; on GCP it authenticates with Application Default Credentials (the
Cloud Run service account, or your gcloud login locally), so there are no keys.

Layout:
  <root>/gold/dim_openings.parquet
  <root>/gold/dim_results.parquet
  <root>/gold/dim_date.parquet
  <root>/gold/fact_games/user=<username>/year=<yyyy>/month=<mm>/games.parquet

Each user's job only writes under its own user= folder, and each write replaces
exactly one month file. So there is no read-union-dedup-rewrite of a shared fact
table, and signup backfills can't clash with the weekly job.
"""

from __future__ import annotations

import os

import duckdb
import pyarrow as pa
import pyarrow.dataset as ds
import pyarrow.fs as pafs
import pyarrow.parquet as pq

STORAGE_ROOT = os.environ.get("STORAGE_ROOT", "./local_storage")


def _fs(root: str) -> tuple[pafs.FileSystem, str]:
    """(filesystem, base path inside it) for a local folder or gs://bucket[/prefix]."""
    if root.startswith("gs://"):
        return pafs.GcsFileSystem(), root.removeprefix("gs://").rstrip("/")
    return pafs.LocalFileSystem(), os.path.abspath(root)


def connect(root: str = STORAGE_ROOT) -> duckdb.DuckDBPyConnection:
    """A DuckDB connection for transforms. Storage I/O goes through pyarrow, so
    nothing here depends on where the gold layer lives."""
    return duckdb.connect()


def fact_partition_path(root: str, username: str, year: int, month: int) -> str:
    return f"{root}/gold/fact_games/user={username.lower()}/year={year}/month={month:02d}/games.parquet"


def fact_glob(root: str, username: str | None = None) -> str:
    """Glob DuckDB can read directly (local roots)."""
    user = username.lower() if username else "*"
    return f"{root}/gold/fact_games/user={user}/*/*/games.parquet"


def _write(table: pa.Table, path: str, root: str) -> None:
    fs, base = _fs(root)
    rel = path[len(root):].lstrip("/")
    target = f"{base}/{rel}"
    if isinstance(fs, pafs.LocalFileSystem):  # GCS has no folders; creating them leaves marker objects
        fs.create_dir(target.rsplit("/", 1)[0], recursive=True)
    pq.write_table(table, target, filesystem=fs)


def write_fact_games(con: duckdb.DuckDBPyConnection, fact: pa.Table, root: str = STORAGE_ROOT) -> list[str]:
    """Write fact rows, one file per (user, archive month). Overwrites those months only."""
    con.register("_fact_to_write", fact)
    try:
        keys = con.execute(
            "SELECT DISTINCT username, archive_year, archive_month FROM _fact_to_write ORDER BY 2, 3"
        ).fetchall()
        written = []
        for username, year, month in keys:
            part = con.sql(
                "SELECT * FROM _fact_to_write WHERE username = ? AND archive_year = ? AND archive_month = ?",
                params=[username, year, month],
            ).to_arrow_table()
            path = fact_partition_path(root, username, year, month)
            _write(part, path, root)
            written.append(path)
        return written
    finally:
        con.unregister("_fact_to_write")


def read_fact_games(username: str, root: str = STORAGE_ROOT) -> pa.Table | None:
    """All stored fact rows for one user (None if they have none)."""
    fs, base = _fs(root)
    folder = f"{base}/gold/fact_games/user={username.lower()}"
    if fs.get_file_info(folder).type == pafs.FileType.NotFound:  # on GCS: no objects under the prefix
        return None
    # No hive partitioning: the files already carry username/archive_year/archive_month.
    dataset = ds.dataset(folder, filesystem=fs, format="parquet")
    return dataset.to_table() if dataset.files else None


def write_dims(con: duckdb.DuckDBPyConnection, dims: dict[str, pa.Table], root: str = STORAGE_ROOT) -> None:
    for name, table in dims.items():
        _write(table, f"{root}/gold/{name}.parquet", root)
