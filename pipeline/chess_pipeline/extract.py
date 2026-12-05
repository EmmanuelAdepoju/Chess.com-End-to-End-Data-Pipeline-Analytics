"""Chess.com PubAPI client: player lookup, archive list, archive months.

Rules the API asks for (and that keep us off its rate limiter):
  - Requests strictly one at a time. A process-wide lock serialises every call,
    so concurrent API requests on one Cloud Run instance still queue.
  - An honest User-Agent with a contact address (CHESSCOM_CONTACT env var).
  - Retry 429 and 5xx with exponential backoff; honour Retry-After.
  - Re-fetches send If-None-Match; an unchanged month comes back as 304.

    client = ChessComClient()
    months = months_for_year(client.archives("rhythmbear1"), 2025)
    for archive in months:
        result = client.fetch_month(archive)
"""

from __future__ import annotations

import os
import random
import re
import threading
import time
from dataclasses import dataclass
from typing import Callable

import httpx

BASE_URL = "https://api.chess.com/pub"
USER_AGENT = "chess-wrapped/1.0"

RETRY_STATUSES = {429, 500, 502, 503, 504}
MAX_BACKOFF_SECS = 30.0

_USERNAME_RE = re.compile(r"^[a-z0-9_-]{1,50}$")
_ARCHIVE_RE = re.compile(r"^https://api\.chess\.com/pub/player/([a-z0-9_-]+)/games/(\d{4})/(\d{2})$")

# One lock per process: Chess.com answers parallel requests with 429.
_SERIAL = threading.Lock()


class ChessComError(Exception):
    """Unexpected response from Chess.com."""


class PlayerNotFound(ChessComError):
    """Chess.com has no player with that username (404)."""


class ChessComUnavailable(ChessComError):
    """Chess.com kept failing (429, 5xx or network) after every retry."""


@dataclass(frozen=True, order=True)
class Archive:
    """One archive month. year/month are Chess.com's bucket, the partition key."""

    year: int
    month: int
    url: str

    @classmethod
    def from_url(cls, url: str) -> "Archive":
        m = _ARCHIVE_RE.match(url.lower())
        if not m:
            raise ValueError(f"not a Chess.com archive URL: {url!r}")
        return cls(year=int(m.group(2)), month=int(m.group(3)), url=url)


@dataclass(frozen=True)
class MonthResult:
    archive: Archive
    games: list[dict] | None  # None when not_modified
    etag: str | None
    not_modified: bool = False


def normalise_username(username: str) -> str:
    u = username.strip().lower()
    if not _USERNAME_RE.match(u):
        raise ValueError(f"invalid Chess.com username: {username!r}")
    return u


def months_for_year(archives: list[Archive], year: int) -> list[Archive]:
    """Archive months needed for a Wrapped of `year`, oldest first.

    Y-01..Y-12, plus (Y-1)-12 and (Y+1)-01 when listed: archive months don't
    follow UTC (or local) months, so a game that ended locally in year Y can sit
    in a neighbouring archive. build_wrapped's local-year filter decides.
    """
    wanted = {(year - 1, 12), (year + 1, 1)} | {(year, m) for m in range(1, 13)}
    return sorted(a for a in archives if (a.year, a.month) in wanted)


class ChessComClient:
    def __init__(
        self,
        contact: str | None = None,
        *,
        transport: httpx.BaseTransport | None = None,
        timeout: float = 20.0,
        max_retries: int = 5,
        backoff_base: float = 1.0,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        contact = contact or os.environ.get("CHESSCOM_CONTACT")
        ua = f"{USER_AGENT} (contact: {contact})" if contact else USER_AGENT
        self._http = httpx.Client(
            transport=transport,
            timeout=timeout,
            headers={"User-Agent": ua, "Accept": "application/json"},
            follow_redirects=True,
        )
        self._max_retries = max_retries
        self._backoff_base = backoff_base
        self._sleep = sleep

    def close(self) -> None:
        self._http.close()

    def __enter__(self) -> "ChessComClient":
        return self

    def __exit__(self, *exc) -> None:
        self.close()

    # ------------------------------------------------------------ public

    def player_exists(self, username: str) -> bool:
        resp = self._get(f"{BASE_URL}/player/{normalise_username(username)}")
        if resp.status_code == 404:
            return False
        self._expect_ok(resp)
        return True

    def archives(self, username: str) -> list[Archive]:
        """Months the player has games in, oldest first."""
        u = normalise_username(username)
        resp = self._get(f"{BASE_URL}/player/{u}/games/archives")
        if resp.status_code == 404:
            raise PlayerNotFound(u)
        self._expect_ok(resp)
        return sorted(Archive.from_url(url) for url in resp.json().get("archives", []))

    def fetch_month(self, archive: Archive | str, etag: str | None = None) -> MonthResult:
        """One archive month. Pass the ETag from a previous fetch to get a cheap 304."""
        if isinstance(archive, str):
            archive = Archive.from_url(archive)
        resp = self._get(archive.url, etag=etag)
        if resp.status_code == 304:
            return MonthResult(archive, None, etag, not_modified=True)
        if resp.status_code == 404:
            raise PlayerNotFound(archive.url)
        self._expect_ok(resp)
        return MonthResult(archive, resp.json().get("games", []), resp.headers.get("etag"))

    def fetch_year(self, username: str, year: int) -> list[MonthResult]:
        """Every archive month a Wrapped of `year` needs (see months_for_year)."""
        return [self.fetch_month(a) for a in months_for_year(self.archives(username), year)]

    # ------------------------------------------------------------ internals

    def _get(self, url: str, etag: str | None = None) -> httpx.Response:
        headers = {"If-None-Match": etag} if etag else {}
        last_error = "no attempt made"
        for attempt in range(self._max_retries + 1):
            try:
                with _SERIAL:
                    resp = self._http.get(url, headers=headers)
            except (httpx.TimeoutException, httpx.TransportError) as e:
                last_error = f"{type(e).__name__}: {e}"
                retry_after = None
            else:
                if resp.status_code not in RETRY_STATUSES:
                    return resp
                last_error = f"HTTP {resp.status_code}"
                retry_after = _retry_after_secs(resp)
            if attempt < self._max_retries:
                self._sleep(self._backoff(attempt, retry_after))
        raise ChessComUnavailable(f"{url}: {last_error} after {self._max_retries + 1} attempts")

    def _backoff(self, attempt: int, retry_after: float | None) -> float:
        if retry_after is not None:
            return min(retry_after, MAX_BACKOFF_SECS)
        delay = self._backoff_base * (2 ** attempt)
        return min(delay + random.uniform(0, delay / 2), MAX_BACKOFF_SECS)

    @staticmethod
    def _expect_ok(resp: httpx.Response) -> None:
        if resp.status_code != 200:
            raise ChessComError(f"{resp.request.url}: unexpected HTTP {resp.status_code}")


def _retry_after_secs(resp: httpx.Response) -> float | None:
    value = resp.headers.get("retry-after")
    try:
        return max(0.0, float(value)) if value else None
    except ValueError:
        return None  # HTTP-date form: fall back to our own backoff
