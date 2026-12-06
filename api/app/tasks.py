"""Queueing background work: Cloud Tasks -> the private worker service.

The queue (infra/worker.tf) dispatches one task at a time, so backfills never
run in parallel against Chess.com, and retries failed tasks with backoff.
"""

from __future__ import annotations

import json
import logging
from typing import Protocol

log = logging.getLogger(__name__)

DISPATCH_DEADLINE_SECS = 600


class TaskQueue(Protocol):
    def enqueue_backfill(self, username: str) -> None: ...


class MemoryQueue:
    def __init__(self) -> None:
        self.backfills: list[str] = []

    def enqueue_backfill(self, username: str) -> None:
        self.backfills.append(username)
        log.info("backfill queued in memory (no TASKS_QUEUE) user=%s", username)


class CloudTasksQueue:
    def __init__(self, client, *, queue: str, worker_url: str, invoker_sa: str) -> None:
        self._client = client
        self._queue = queue  # projects/<p>/locations/<r>/queues/<name>
        self._worker_url = worker_url.rstrip("/")
        self._invoker_sa = invoker_sa

    def enqueue_backfill(self, username: str) -> None:
        task = {
            "http_request": {
                "http_method": "POST",
                "url": f"{self._worker_url}/internal/backfill",
                "headers": {"Content-Type": "application/json"},
                "body": json.dumps({"username": username}).encode(),
                # Cloud Run checks this token: only cw-tasks may invoke the worker.
                "oidc_token": {"service_account_email": self._invoker_sa, "audience": self._worker_url},
            },
            "dispatch_deadline": {"seconds": DISPATCH_DEADLINE_SECS},
        }
        created = self._client.create_task(parent=self._queue, task=task)
        log.info("backfill queued user=%s task=%s", username, created.name.rsplit("/", 1)[-1])
