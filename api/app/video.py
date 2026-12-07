"""The downloadable MP4: POST /api/video asks for it, and the page polls the same call.

    ready      the MP4 is in the bucket: here's a signed link (1 hour)
    rendering  queued or in progress on the render service (render/)

Videos are named by the Wrapped they show: videos/<user>_<year>_<hash>.mp4,
where the hash covers the payload minus generated_at. A repeat request is
then just a lookup, and a Wrapped rebuilt with new games gets a new video.
The bucket deletes them after 30 days (infra/main.tf).

renders/<user>_<year> (Firestore) remembers what was queued and when, so
polling doesn't queue the same render again; after RENDER_STALE with no file,
the render is treated as failed and the next request queues it again. The
record expires after 30 days, like the video.
"""

from __future__ import annotations

import hashlib
import json
import logging
import threading
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Callable, Protocol

from .wrapped import WrappedService

log = logging.getLogger(__name__)

RENDER_STALE = timedelta(minutes=15)
EXPECTED_SECONDS = 60  # a full Wrapped renders in ~40 s on the render service (4 vCPU), plus a cold start
LINK_TTL = timedelta(hours=1)
RECORD_TTL = timedelta(days=30)  # renders/ docs: Firestore deletes them at expire_at (infra/main.tf)


class NoGames(Exception):
    """The Wrapped has no slides, so there's no video to make."""


@dataclass(frozen=True)
class VideoStatus:
    status: str  # "ready" | "rendering"
    url: str | None = None
    filename: str | None = None

    def body(self) -> dict:
        if self.status == "ready":
            return {"status": "ready", "url": self.url, "filename": self.filename}
        return {"status": "rendering", "expected_seconds": EXPECTED_SECONDS}


class VideoStore(Protocol):
    def exists(self, name: str) -> bool: ...
    def signed_url(self, name: str, filename: str) -> str: ...


class RenderLog(Protocol):
    def get(self, key: str) -> dict | None: ...
    def put(self, key: str, doc: dict) -> None: ...


class RenderQueue(Protocol):
    def enqueue_render(self, name: str, stats: dict) -> None: ...


def payload_hash(payload: dict) -> str:
    stable = {k: v for k, v in payload.items() if k != "generated_at"}
    return hashlib.sha256(json.dumps(stable, sort_keys=True, separators=(",", ":")).encode()).hexdigest()[:12]


class VideoService:
    def __init__(
        self,
        wrapped: WrappedService,
        store: VideoStore,
        renders: RenderLog,
        queue: RenderQueue,
        *,
        clock: Callable[[], datetime] = lambda: datetime.now(timezone.utc),
    ) -> None:
        self._wrapped = wrapped
        self._store = store
        self._renders = renders
        self._queue = queue
        self._clock = clock

    def request(
        self,
        username: str,
        tz: str,
        year: int | None = None,
        *,
        before_build: Callable[[], None] | None = None,
        before_render: Callable[[], None] | None = None,
    ) -> VideoStatus:
        """`before_render` runs only when a new render is queued (a rate limit that may raise)."""
        payload = self._wrapped.get(username, tz, before_build=before_build, year=year).payload
        if not payload.get("slides"):
            raise NoGames(username)
        user, yr = payload["player"]["username"], payload["player"]["year"]
        digest = payload_hash(payload)
        name = f"videos/{user}_{yr}_{digest}.mp4"
        filename = f"chess-wrapped-{user}-{yr}.mp4"

        if self._store.exists(name):
            return VideoStatus("ready", self._store.signed_url(name, filename), filename)

        key, now = f"{user}_{yr}", self._clock()
        queued = self._renders.get(key)
        if queued and queued.get("hash") == digest and now - queued["requested_at"] < RENDER_STALE:
            return VideoStatus("rendering")

        if before_render:
            before_render()
        self._queue.enqueue_render(name, payload)
        self._renders.put(key, {"hash": digest, "object": name, "requested_at": now, "expire_at": now + RECORD_TTL})
        log.info("render queued user=%s year=%s object=%s", user, yr, name)
        return VideoStatus("rendering")


# ---------------------------------------------------------------- backends

class MemoryVideoStore:
    def __init__(self) -> None:
        self.objects: set[str] = set()

    def exists(self, name: str) -> bool:
        return name in self.objects

    def signed_url(self, name: str, filename: str) -> str:
        return f"https://storage.example/{name}?download={filename}"


class MemoryRenderLog:
    def __init__(self) -> None:
        self.docs: dict[str, dict] = {}
        self._lock = threading.Lock()

    def get(self, key: str) -> dict | None:
        with self._lock:
            doc = self.docs.get(key)
            return dict(doc) if doc else None

    def put(self, key: str, doc: dict) -> None:
        with self._lock:
            self.docs[key] = dict(doc)


class MemoryRenderQueue:
    def __init__(self) -> None:
        self.renders: list[tuple[str, dict]] = []

    def enqueue_render(self, name: str, stats: dict) -> None:
        self.renders.append((name, stats))
        log.info("render queued in memory (no RENDER_QUEUE) object=%s", name)


class FirestoreRenderLog:
    COLLECTION = "renders"

    def __init__(self, firestore_client) -> None:
        self._docs = firestore_client.collection(self.COLLECTION)

    def get(self, key: str) -> dict | None:
        snap = self._docs.document(key).get()
        return snap.to_dict() if snap.exists else None

    def put(self, key: str, doc: dict) -> None:
        self._docs.document(key).set(doc)


class GcsVideoStore:
    """Signed links from Cloud Run: the service account signs through the IAM
    API (it holds Token Creator on itself), so there's no key file."""

    def __init__(self, storage_client, bucket: str) -> None:
        self._bucket = storage_client.bucket(bucket)
        self._creds = None
        self._lock = threading.Lock()

    def exists(self, name: str) -> bool:
        return self._bucket.blob(name).exists()

    def signed_url(self, name: str, filename: str) -> str:
        import google.auth
        from google.auth.transport.requests import Request

        with self._lock:
            if self._creds is None:
                self._creds, _ = google.auth.default()
            if not self._creds.valid:
                self._creds.refresh(Request())
            email, token = self._creds.service_account_email, self._creds.token
        return self._bucket.blob(name).generate_signed_url(
            version="v4",
            expiration=LINK_TTL,
            method="GET",
            service_account_email=email,
            access_token=token,
            response_disposition=f'attachment; filename="{filename}"',
            response_type="video/mp4",
        )
