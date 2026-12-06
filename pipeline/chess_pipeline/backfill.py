"""Subscriber backfill (shared by the backfill worker and the weekly job).

    start  = backfill_start(signup_local_date)
    result = run_backfill(client, "rhythmbear1", "Africa/Lagos", start, "gs://<bucket>")

Each archive month from `start` on is fetched (serially), transformed and
written as its own gold partition, so a rerun overwrites exactly those files.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date

import pyarrow.compute as pc

from .extract import Archive, ChessComClient
from .storage import STORAGE_ROOT, connect, write_fact_games
from .transform import build_fact_games


def backfill_start(signup: date) -> date:
    """First day of history to load for a new subscriber.

    From 1 January of the signup year, or of the year before when signing up
    in January-March, so there are always at least ~3 months of games.
    Caps a signup at ~15 archive calls.
    """
    return date(signup.year - 1 if signup.month <= 3 else signup.year, 1, 1)


def months_to_fetch(archives: list[Archive], start: date) -> list[Archive]:
    """Listed archive months from `start`'s month on, oldest first."""
    return sorted(a for a in archives if (a.year, a.month) >= (start.year, start.month))


@dataclass
class BackfillResult:
    months: list[str] = field(default_factory=list)  # "YYYY-MM" written
    games: int = 0
    # Where the weekly job resumes: the newest archive month (always re-fetched,
    # it keeps growing), its ETag, and the newest game end time stored.
    last_archive: str | None = None
    last_archive_etag: str | None = None
    last_game_end_utc: str | None = None

    def watermark(self) -> dict:
        return {
            "last_archive": self.last_archive,
            "last_archive_etag": self.last_archive_etag,
            "last_game_end_utc": self.last_game_end_utc,
        }


def run_backfill(
    client: ChessComClient,
    username: str,
    tz: str,
    start: date,
    root: str = STORAGE_ROOT,
) -> BackfillResult:
    con = connect(root)
    result = BackfillResult()
    newest_end = None
    for archive in months_to_fetch(client.archives(username), start):
        month = client.fetch_month(archive)
        fact = build_fact_games(month.games, username, tz, archive.year, archive.month, con=con)
        if fact.num_rows:
            write_fact_games(con, fact, root)
            end = pc.max(fact.column("end_time_utc")).as_py()
            newest_end = end if newest_end is None or end > newest_end else newest_end
        key = f"{archive.year}-{archive.month:02d}"
        result.months.append(key)
        result.games += fact.num_rows
        result.last_archive, result.last_archive_etag = key, month.etag
    result.last_game_end_utc = newest_end.isoformat() if newest_end else None
    return result
