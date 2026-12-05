"""Wrapped cache: Firestore holds the index doc, GCS holds the payload.

    Firestore  wrapped_cache/<user>_<year>   {username, year, timezone, contract_version,
                                              created_at, gcs_uri, games}
    GCS        gs://<bucket>/stats/<user>_<year>.json

The payload lives in GCS (per the handoff design) next to where the v1.1 MP4s
will go; the bucket's lifecycle rule deletes it after 30 days. A heavy year's
payload is ~10 KB, so it would also fit in the Firestore doc itself.
"""

from __future__ import annotations

import json
import threading
from dataclasses import dataclass
from datetime import datetime
from typing import Protocol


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


class FirestoreGcsCache:
    COLLECTION = "wrapped_cache"

    def __init__(self, firestore_client, storage_client, bucket: str) -> None:
        self._docs = firestore_client.collection(self.COLLECTION)
        self._bucket = storage_client.bucket(bucket)

    @staticmethod
    def _object_name(key: str) -> str:
        return f"stats/{key}.json"

    def get(self, key: str) -> CacheEntry | None:
        snap = self._docs.document(key).get()
        if not snap.exists:
            return None
        doc = snap.to_dict()
        blob = self._bucket.blob(self._object_name(key))
        if not blob.exists():  # expired by the bucket lifecycle
            return None
        return CacheEntry(
            username=doc["username"],
            year=doc["year"],
            timezone=doc["timezone"],
            contract_version=doc["contract_version"],
            created_at=doc["created_at"],
            payload=json.loads(blob.download_as_bytes()),
        )

    def put(self, key: str, entry: CacheEntry) -> None:
        # Payload first, index second: a reader never sees a doc without its object.
        blob = self._bucket.blob(self._object_name(key))
        blob.upload_from_string(json.dumps(entry.payload, separators=(",", ":")), content_type="application/json")
        slides = entry.payload.get("slides") or {}
        self._docs.document(key).set({
            "username": entry.username,
            "year": entry.year,
            "timezone": entry.timezone,
            "contract_version": entry.contract_version,
            "created_at": entry.created_at,
            "gcs_uri": f"gs://{self._bucket.name}/{blob.name}",
            "games": (slides.get("intro") or {}).get("games_played", 0),
        })
