"""Build (or reuse) a user's Wrapped payload.

    WrappedService.get(username, tz)
      1. normalise the username, validate the timezone, pick the year
      2. cache hit (same tz, same contract version, < TTL old) -> return it
      3. else fetch the year from Chess.com, transform in memory, build the
         payload, validate it against the contract (fail closed), cache it
"""

from __future__ import annotations

import json
import logging
import threading
import time
import zlib
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Callable
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import jsonschema
import pyarrow as pa

from chess_pipeline import build_fact_games
from chess_pipeline.extract import ChessComClient, normalise_username
from chess_pipeline.stats import CONTRACT_VERSION, build_wrapped

from .cache import Cache, CacheEntry

log = logging.getLogger(__name__)

SCHEMA_PATH = Path(__file__).resolve().parents[2] / "pipeline" / "contracts" / "wrapped_stats.schema.json"


class InvalidTimezone(ValueError):
    pass


class InvalidYear(ValueError):
    pass


class ContractViolation(RuntimeError):
    """The payload we built doesn't match the contract. Never sent to a user."""


def validate_timezone(tz: str) -> str:
    try:
        ZoneInfo(tz)
    except (ZoneInfoNotFoundError, ValueError) as e:
        raise InvalidTimezone(tz) from e
    return tz


def wrapped_year(now_utc: datetime, tz: str) -> int:
    """The year to wrap: last year through 31 January (user's local date), then this year."""
    today: date = now_utc.astimezone(ZoneInfo(tz)).date()
    return today.year - 1 if today.month == 1 else today.year


def load_validator() -> jsonschema.Draft202012Validator:
    schema = json.loads(SCHEMA_PATH.read_text())
    return jsonschema.Draft202012Validator(schema, format_checker=jsonschema.FormatChecker())


@dataclass(frozen=True)
class WrappedResult:
    payload: dict
    cache_hit: bool


class WrappedService:
    def __init__(
        self,
        client: ChessComClient,
        cache: Cache,
        *,
        ttl: timedelta = timedelta(hours=24),
        clock: Callable[[], datetime] = lambda: datetime.now(timezone.utc),
        validator: jsonschema.Draft202012Validator | None = None,
    ) -> None:
        self._client = client
        self._cache = cache
        self._ttl = ttl
        self._clock = clock
        self._validator = validator or load_validator()
        # Requests for the same user wait for one build instead of each fetching
        # the year (striped so the lock table never grows).
        self._stripes = [threading.Lock() for _ in range(64)]

    def get(
        self,
        username: str,
        tz: str,
        before_build: Callable[[], None] | None = None,
        year: int | None = None,
    ) -> WrappedResult:
        """`before_build` runs only when a fresh build is needed (e.g. a rate limit that may raise).

        `year` defaults to wrapped_year(); only that year or the one before is
        allowed (the "see last year's instead" button), so the cache stays small.
        """
        username = normalise_username(username)
        tz = validate_timezone(tz)
        default = wrapped_year(self._clock(), tz)
        if year is None:
            year = default
        elif year not in (default, default - 1):
            raise InvalidYear(year)
        key = f"{username}_{year}"

        hit = self._fresh(key, tz)
        if hit:
            return WrappedResult(hit, cache_hit=True)

        with self._stripes[zlib.crc32(key.encode()) % len(self._stripes)]:
            hit = self._fresh(key, tz)  # someone may have built it while we waited
            if hit:
                return WrappedResult(hit, cache_hit=True)
            if before_build:
                before_build()
            payload = self._build(username, year, tz)
            self._store(key, username, year, tz, payload)
            return WrappedResult(payload, cache_hit=False)

    # ------------------------------------------------------------ internals

    def _fresh(self, key: str, tz: str) -> dict | None:
        try:
            entry = self._cache.get(key)
        except Exception:
            log.exception("cache read failed for %s; rebuilding", key)
            return None
        if (
            entry is None
            or entry.timezone != tz
            or entry.contract_version != CONTRACT_VERSION
            or self._clock() - entry.created_at > self._ttl
        ):
            return None
        return entry.payload

    def _build(self, username: str, year: int, tz: str) -> dict:
        t0 = time.perf_counter()
        months = self._client.fetch_year(username, year)
        t_fetch = time.perf_counter() - t0

        facts = [build_fact_games(m.games, username, tz, m.archive.year, m.archive.month) for m in months]
        fact = pa.concat_tables(facts) if facts else build_fact_games([], username, tz, year, 1)
        payload = build_wrapped(fact, username, year, tz)

        errors = [f"{list(e.path)}: {e.message}" for e in self._validator.iter_errors(payload)]
        if errors:
            log.error("contract violation for %s %s: %s", username, year, errors[:10])
            raise ContractViolation(f"{len(errors)} contract errors")

        log.info(
            "built wrapped user=%s year=%s months=%d rows=%d fetch_s=%.1f total_s=%.1f",
            username, year, len(months), fact.num_rows, t_fetch, time.perf_counter() - t0,
        )
        return payload

    def _store(self, key: str, username: str, year: int, tz: str, payload: dict) -> None:
        entry = CacheEntry(
            username=username,
            year=year,
            timezone=tz,
            contract_version=CONTRACT_VERSION,
            created_at=self._clock(),
            payload=payload,
        )
        try:
            self._cache.put(key, entry)
        except Exception:  # the user still gets their Wrapped
            log.exception("cache write failed for %s", key)
