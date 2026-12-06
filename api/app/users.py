"""Subscriber records (Firestore users/<username>) and their stored games (gold layer)."""

from __future__ import annotations

import threading
from typing import Protocol


class UserStore(Protocol):
    def get(self, username: str) -> dict | None: ...
    def put(self, username: str, doc: dict) -> None: ...  # replaces the whole doc
    def update(self, username: str, fields: dict) -> bool: ...  # only these fields; False if no doc
    def delete(self, username: str) -> None: ...
    def active(self) -> list[dict]: ...  # every doc with status "active"


class GoldStore(Protocol):
    def delete_user(self, username: str) -> int: ...  # returns objects deleted


class MemoryUserStore:
    def __init__(self) -> None:
        self.docs: dict[str, dict] = {}
        self._lock = threading.Lock()

    def get(self, username: str) -> dict | None:
        with self._lock:
            doc = self.docs.get(username)
            return dict(doc) if doc else None

    def put(self, username: str, doc: dict) -> None:
        with self._lock:
            self.docs[username] = dict(doc)

    def update(self, username: str, fields: dict) -> bool:
        with self._lock:
            if username not in self.docs:
                return False
            self.docs[username].update(fields)
            return True

    def delete(self, username: str) -> None:
        with self._lock:
            self.docs.pop(username, None)

    def active(self) -> list[dict]:
        with self._lock:
            return [dict(d) for d in self.docs.values() if d.get("status") == "active"]


class FirestoreUserStore:
    COLLECTION = "users"

    def __init__(self, firestore_client) -> None:
        self._docs = firestore_client.collection(self.COLLECTION)

    def get(self, username: str) -> dict | None:
        snap = self._docs.document(username).get()
        return snap.to_dict() if snap.exists else None

    def put(self, username: str, doc: dict) -> None:
        self._docs.document(username).set(doc)

    def update(self, username: str, fields: dict) -> bool:
        from google.api_core.exceptions import NotFound

        try:
            self._docs.document(username).update(fields)  # fails if the doc was deleted
        except NotFound:
            return False
        return True

    def delete(self, username: str) -> None:
        self._docs.document(username).delete()

    def active(self) -> list[dict]:
        from google.cloud.firestore_v1.base_query import FieldFilter

        return [s.to_dict() for s in self._docs.where(filter=FieldFilter("status", "==", "active")).stream()]


def gold_prefix(username: str) -> str:
    """Matches chess_pipeline.storage: <root>/gold/fact_games/user=<u>/year=/month=/games.parquet."""
    return f"gold/fact_games/user={username}/"


class MemoryGoldStore:
    def __init__(self) -> None:
        self.objects: set[str] = set()

    def delete_user(self, username: str) -> int:
        gone = {o for o in self.objects if o.startswith(gold_prefix(username))}
        self.objects -= gone
        return len(gone)


class GcsGoldStore:
    def __init__(self, storage_client, bucket: str) -> None:
        self._client = storage_client
        self._bucket = bucket

    def delete_user(self, username: str) -> int:
        blobs = list(self._client.list_blobs(self._bucket, prefix=gold_prefix(username)))
        for blob in blobs:
            blob.delete()
        return len(blobs)
