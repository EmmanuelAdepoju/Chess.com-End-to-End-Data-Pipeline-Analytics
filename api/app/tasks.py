"""Queueing background work through Cloud Tasks.

Backfills go to the private worker; the `backfill` queue (infra/worker.tf)
dispatches one at a time, so they never run in parallel against Chess.com.
MP4 renders go to the private render service on the `render` queue
(infra/render.tf). Both queues retry failed tasks with backoff.
"""

from __future__ import annotations

import json
import logging
from typing import Protocol

log = logging.getLogger(__name__)

DISPATCH_DEADLINE_SECS = 600
RENDER_DEADLINE_SECS = 900  # matches the render service's request timeout


class TaskQueue(Protocol):
    def enqueue_backfill(self, username: str) -> None: ...


class MemoryQueue:
    def __init__(self) -> None:
        self.backfills: list[str] = []

    def enqueue_backfill(self, username: str) -> None:
        self.backfills.append(username)
        log.info("backfill queued in memory (no TASKS_QUEUE) user=%s", username)


class CloudTasks:
    """POSTs a JSON body to a private Cloud Run service through a Cloud Tasks queue."""

    def __init__(self, client, *, queue: str, target_url: str, invoker_sa: str, deadline_secs: int) -> None:
        self._client = client
        self._queue = queue  # projects/<p>/locations/<r>/queues/<name>
        self._target = target_url.rstrip("/")
        self._invoker_sa = invoker_sa
        self._deadline = deadline_secs

    def _post(self, path: str, body: dict) -> str:
        task = {
            "http_request": {
                "http_method": "POST",
                "url": f"{self._target}{path}",
                "headers": {"Content-Type": "application/json"},
                "body": json.dumps(body).encode(),
                # Cloud Run checks this token: only cw-tasks may invoke the private services.
                "oidc_token": {"service_account_email": self._invoker_sa, "audience": self._target},
            },
            "dispatch_deadline": {"seconds": self._deadline},
        }
        return self._client.create_task(parent=self._queue, task=task).name.rsplit("/", 1)[-1]


class CloudTasksQueue(CloudTasks):
    """Backfills, to the worker."""

    def __init__(self, client, *, queue: str, worker_url: str, invoker_sa: str) -> None:
        super().__init__(client, queue=queue, target_url=worker_url, invoker_sa=invoker_sa,
                         deadline_secs=DISPATCH_DEADLINE_SECS)

    def enqueue_backfill(self, username: str) -> None:
        task = self._post("/internal/backfill", {"username": username})
        log.info("backfill queued user=%s task=%s", username, task)


class CloudTasksRenderQueue(CloudTasks):
    """MP4 renders, to the render service (render/). The payload travels in the
    task (~10 KB; tasks take up to 1 MB), so the renderer needs no database."""

    def __init__(self, client, *, queue: str, render_url: str, invoker_sa: str) -> None:
        super().__init__(client, queue=queue, target_url=render_url, invoker_sa=invoker_sa,
                         deadline_secs=RENDER_DEADLINE_SECS)

    def enqueue_render(self, name: str, stats: dict) -> None:
        task = self._post("/render", {"object": name, "stats": stats})
        log.info("render queued object=%s task=%s", name, task)
