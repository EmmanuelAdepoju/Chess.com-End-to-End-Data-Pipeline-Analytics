"""Wrapped cache: one Firestore doc per user and year.

    wrapped_cache/<user>_<year>  {username, year, timezone, contract_version,
                                  created_at, expire_at, games, payload}

`payload` is the Wrapped JSON as a string (~10 KB for a heavy year, well under
Firestore's 1 MiB doc limit). It's exempt from indexing, and a TTL policy on
`expire_at` deletes the doc 30 days after it's written (see infra/main.tf).
Freshness for serving (24 h by default) is decided by the caller from created_at.
"""

from __future__ import annotations

import json
import threading
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Protocol

RETENTION = timedelta(days=30)


@dataclass(frozen=True)
class CacheEntry:
    username: str
    year: int
    timezone: str
    contract_version: str
    created_at: datetime  # timezone-aware UTC
    payload: dict


class Cache(Protocol):
    def get(self, key: str) -> CacheEntry | None: ...
    def put(self, key: str, entry: CacheEntry) -> None: ...


class MemoryCache:
    """Process-local cache for local dev and tests."""

    def __init__(self) -> None:
        self._data: dict[str, CacheEntry] = {}
        self._lock = threading.Lock()

    def get(self, key: str) -> CacheEntry | None:
        with self._lock:
            return self._data.get(key)

    def put(self, key: str, entry: CacheEntry) -> None:
        with self._lock:
            self._data[key] = entry


class FirestoreCache:
    COLLECTION = "wrapped_cache"

    def __init__(self, firestore_client) -> None:
        self._docs = firestore_client.collection(self.COLLECTION)

    def get(self, key: str) -> CacheEntry | None:
        snap = self._docs.document(key).get()
        if not snap.exists:
            return None
        doc = snap.to_dict()
        if "payload" not in doc:
            return None
        return CacheEntry(
            username=doc["username"],
            year=doc["year"],
            timezone=doc["timezone"],
            contract_version=doc["contract_version"],
            created_at=doc["created_at"],
            payload=json.loads(doc["payload"]),
        )

    def put(self, key: str, entry: CacheEntry) -> None:
        slides = entry.payload.get("slides") or {}
        self._docs.document(key).set({
            "username": entry.username,
            "year": entry.year,
            "timezone": entry.timezone,
            "contract_version": entry.contract_version,
            "created_at": entry.created_at,
            "expire_at": entry.created_at + RETENTION,
            "games": (slides.get("intro") or {}).get("games_played", 0),
            "payload": json.dumps(entry.payload, separators=(",", ":")),
        })
