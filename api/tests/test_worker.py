import json
from datetime import datetime, timezone

import httpx
import pytest
from fastapi.testclient import TestClient

from app.mailer import MemoryMailer
from app.subscriptions import EmailSettings, SubscriptionService
from app.tasks import CloudTasksQueue, MemoryQueue
from app.users import MemoryGoldStore, MemoryUserStore
from app.worker import BackfillRunner, create_worker_app
from chess_pipeline.extract import ChessComClient
from chess_pipeline.storage import read_fact_games

ACTIVE = {
    "username": "rhythmbear1", "status": "active", "email": "me@example.com", "timezone": "Africa/Lagos",
    "backfill_start": "2024-01-01", "backfill_status": "pending", "unsubscribe_token": "tok",
}


class RecordingGold(MemoryGoldStore):
    def __init__(self):
        super().__init__()
        self.deleted = []

    def delete_user(self, username):
        self.deleted.append(username)
        return 0


@pytest.fixture
def users():
    store = MemoryUserStore()
    store.put("rhythmbear1", dict(ACTIVE))
    return store


@pytest.fixture
def gold():
    return RecordingGold()


@pytest.fixture
def client(chesscom):
    return ChessComClient(transport=httpx.MockTransport(chesscom), sleep=lambda _: None, max_retries=1)


@pytest.fixture
def runner(client, users, gold, tmp_path, clock):
    return BackfillRunner(client, users, gold, str(tmp_path), clock=clock)


@pytest.fixture
def worker(runner):
    return TestClient(create_worker_app(runner))


def test_backfill_stores_games_and_watermark(worker, users, tmp_path):
    resp = worker.post("/internal/backfill", json={"username": "rhythmbear1"})
    assert resp.json() == {"result": "done"}
    doc = users.get("rhythmbear1")
    assert doc["backfill_status"] == "done" and doc["games_stored"] == 514 and doc["backfill_error"] is None
    assert doc["watermark"]["last_archive"] == "2024-01" and doc["watermark"]["last_archive_etag"] == 'W/"x"'
    assert read_fact_games("rhythmbear1", str(tmp_path)).num_rows == 514


def test_duplicate_task_does_nothing(worker, chesscom):
    worker.post("/internal/backfill", json={"username": "rhythmbear1"})
    calls = len(chesscom.calls)
    assert worker.post("/internal/backfill", json={"username": "rhythmbear1"}).json() == {"result": "already_done"}
    assert len(chesscom.calls) == calls


@pytest.mark.parametrize("change", [{"status": "unsubscribed"}, None])
def test_skips_unsubscribed_or_deleted(worker, users, chesscom, change):
    if change:
        users.update("rhythmbear1", change)
    else:
        users.delete("rhythmbear1")
    assert worker.post("/internal/backfill", json={"username": "rhythmbear1"}).json() == {"result": "skipped"}
    assert chesscom.calls == []


def test_chesscom_down_returns_500_for_retry_then_recovers(worker, users, chesscom):
    chesscom.down = True
    assert worker.post("/internal/backfill", json={"username": "rhythmbear1"}).status_code == 500
    doc = users.get("rhythmbear1")
    assert doc["backfill_status"] == "failed" and doc["backfill_error"] == "ChessComUnavailable"

    chesscom.down = False  # Cloud Tasks retries later
    assert worker.post("/internal/backfill", json={"username": "rhythmbear1"}).json() == {"result": "done"}


def test_missing_player_is_not_retried(worker, users):
    users.put("nobody-here", {**ACTIVE, "username": "nobody-here"})
    resp = worker.post("/internal/backfill", json={"username": "nobody-here"})
    assert resp.status_code == 200 and resp.json() == {"result": "player_not_found"}
    assert users.get("nobody-here")["backfill_error"] == "player_not_found"


def test_delete_during_backfill_removes_written_games(client, gold, tmp_path, clock):
    class DeletedMidway(MemoryUserStore):
        def update(self, username, fields):
            if fields.get("backfill_status") == "done":
                self.delete(username)  # "delete my data" landed while we were writing
            return super().update(username, fields)

    users = DeletedMidway()
    users.put("rhythmbear1", dict(ACTIVE))
    outcome = BackfillRunner(client, users, gold, str(tmp_path), clock=clock).run("rhythmbear1")
    assert outcome == "deleted_meanwhile" and gold.deleted == ["rhythmbear1"]


def test_bad_username_is_not_retried(worker):
    resp = worker.post("/internal/backfill", json={"username": "../etc"})
    assert resp.status_code == 200 and resp.json() == {"result": "invalid_username"}


# ---------------------------------------------------------------- queueing

def test_confirm_queues_one_backfill(client, clock):
    queue = MemoryQueue()
    mailer = MemoryMailer()
    users = MemoryUserStore()
    subs = SubscriptionService(client, users, MemoryGoldStore(), mailer, EmailSettings("CW", "https://w.example"),
                               queue=queue, clock=clock)
    subs.subscribe("rhythmbear1", "me@example.com", "Africa/Lagos")
    token = mailer.outbox[-1].text.split("t=")[1].split()[0]
    subs.confirm("rhythmbear1", token)
    assert queue.backfills == ["rhythmbear1"]

    # Changing email later doesn't queue another backfill once it's done.
    users.update("rhythmbear1", {"backfill_status": "done"})
    subs.subscribe("rhythmbear1", "new@example.com", "Africa/Lagos")
    token = mailer.outbox[-1].text.split("t=")[1].split()[0]
    subs.confirm("rhythmbear1", token)
    assert queue.backfills == ["rhythmbear1"]


def test_queue_failure_does_not_fail_confirm(client, clock):
    class Broken:
        def enqueue_backfill(self, _):
            raise RuntimeError("tasks down")

    mailer = MemoryMailer()
    subs = SubscriptionService(client, MemoryUserStore(), MemoryGoldStore(), mailer,
                               EmailSettings("CW", "https://w.example"), queue=Broken(), clock=clock)
    subs.subscribe("rhythmbear1", "me@example.com", "UTC")
    token = mailer.outbox[-1].text.split("t=")[1].split()[0]
    assert subs.confirm("rhythmbear1", token)["status"] == "active"


def test_cloud_tasks_request_shape():
    class FakeTasks:
        def __init__(self):
            self.calls = []

        def create_task(self, parent, task):
            self.calls.append((parent, task))
            return type("T", (), {"name": f"{parent}/tasks/123"})()

    fake = FakeTasks()
    queue = CloudTasksQueue(fake, queue="projects/p/locations/r/queues/backfill",
                            worker_url="https://worker.example/", invoker_sa="cw-tasks@p.iam.gserviceaccount.com")
    queue.enqueue_backfill("rhythmbear1")
    parent, task = fake.calls[0]
    req = task["http_request"]
    assert parent == "projects/p/locations/r/queues/backfill"
    assert req["url"] == "https://worker.example/internal/backfill" and req["http_method"] == "POST"
    assert json.loads(req["body"]) == {"username": "rhythmbear1"}
    assert req["oidc_token"] == {"service_account_email": "cw-tasks@p.iam.gserviceaccount.com",
                                 "audience": "https://worker.example"}
