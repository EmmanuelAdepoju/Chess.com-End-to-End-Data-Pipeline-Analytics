"""Subscriber backfill (shared by the backfill worker and the weekly job).

    start  = backfill_start(signup_local_date)
    result = run_backfill(client, "rhythmbear1", "Africa/Lagos", start, "gs://<bucket>")

Each archive month from `start` on is fetched (serially), transformed and
written as its own gold partition, so a rerun overwrites exactly those files.

The weekly job calls it again with the stored watermark: then only the
watermark month (with its ETag: unchanged costs a 304) and newer months are
fetched.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, timezone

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
    watermark: dict | None = None,
) -> BackfillResult:
    """Load archive months from `start` on, or only what's new since `watermark`.

    `result.months` lists the months rewritten (a 304 month isn't); the
    watermark fields always describe everything stored so far.
    """
    wm = watermark or {}
    last = wm.get("last_archive")
    result = BackfillResult(
        last_archive=last,
        last_archive_etag=wm.get("last_archive_etag"),
        last_game_end_utc=wm.get("last_game_end_utc"),
    )
    con = connect(root)
    for archive in months_to_fetch(client.archives(username), start):
        key = f"{archive.year}-{archive.month:02d}"
        if last and key < last:
            continue  # stored, and closed archive months don't change
        month = client.fetch_month(archive, etag=result.last_archive_etag if key == last else None)
        result.last_archive, result.last_archive_etag = key, month.etag
        if month.not_modified:
            continue
        fact = build_fact_games(month.games, username, tz, archive.year, archive.month, con=con)
        if fact.num_rows:
            write_fact_games(con, fact, root)
            end = pc.max(fact.column("end_time_utc")).as_py()
            prev = result.last_game_end_utc
            if prev is None or end > datetime.fromisoformat(prev):
                result.last_game_end_utc = end.astimezone(timezone.utc).isoformat()
        result.months.append(key)
        result.games += fact.num_rows
    return result
