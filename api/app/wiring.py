"""Builds backends from the environment, shared by the API and the worker.

BACKEND=firestore on Cloud Run (Firestore, GCS, Cloud Tasks); memory for local dev.
"""

from __future__ import annotations

import os
from functools import lru_cache

from .mailer import MemoryMailer, ResendMailer
from .subscriptions import EmailSettings
from .tasks import CloudTasksQueue, MemoryQueue
from .users import FirestoreUserStore, GcsGoldStore, MemoryGoldStore, MemoryUserStore


def backend() -> str:
    value = os.environ.get("BACKEND") or os.environ.get("CACHE_BACKEND", "memory")
    if value not in ("firestore", "memory"):
        raise ValueError(f"unknown BACKEND {value!r}")
    return value


@lru_cache(maxsize=1)
def firestore_client():
    from google.cloud import firestore

    return firestore.Client(project=os.environ.get("GOOGLE_CLOUD_PROJECT"))


def user_store():
    return FirestoreUserStore(firestore_client()) if backend() == "firestore" else MemoryUserStore()


def gold_store():
    if backend() != "firestore":
        return MemoryGoldStore()
    from google.cloud import storage

    return GcsGoldStore(storage.Client(project=os.environ.get("GOOGLE_CLOUD_PROJECT")), os.environ["GOLD_BUCKET"])


def storage_root() -> str:
    """Root for chess_pipeline.storage: the gold bucket on Cloud Run, a folder locally."""
    if backend() == "firestore":
        return f"gs://{os.environ['GOLD_BUCKET']}"
    return os.environ.get("STORAGE_ROOT", "./local_storage")


def mailer():
    """Resend when RESEND_API_KEY is set, else an in-memory outbox (local dev)."""
    key = os.environ.get("RESEND_API_KEY")
    if not key:
        return MemoryMailer()
    return ResendMailer(key, os.environ.get("EMAIL_FROM", "Chess Wrapped <onboarding@resend.dev>"))


def email_settings() -> EmailSettings:
    if backend() == "firestore":
        base_url = os.environ["PUBLIC_BASE_URL"]  # links in emails must never point at localhost
    else:
        base_url = os.environ.get("PUBLIC_BASE_URL", "http://localhost:8000")
    return EmailSettings(app_name=os.environ.get("APP_NAME", "Chess Wrapped"), public_base_url=base_url)


def backfill_queue():
    """Cloud Tasks when TASKS_QUEUE is set, else an in-memory list (local dev)."""
    queue = os.environ.get("TASKS_QUEUE")
    if not queue:
        return MemoryQueue()
    from google.cloud import tasks_v2

    return CloudTasksQueue(
        tasks_v2.CloudTasksClient(),
        queue=queue,
        worker_url=os.environ["WORKER_URL"],
        invoker_sa=os.environ["TASKS_INVOKER_SA"],
    )
