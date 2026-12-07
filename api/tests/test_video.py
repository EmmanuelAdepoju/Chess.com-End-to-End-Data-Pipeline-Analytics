from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from app.main import Limits, create_app
from app.ratelimit import RateLimiter
from app.tasks import CloudTasksRenderQueue
from app.video import (
    MemoryRenderLog, MemoryRenderQueue, MemoryVideoStore, VideoService, payload_hash,
)

BODY = {"username": "rhythmbear1", "tz": "Africa/Lagos"}


@pytest.fixture
def store():
    return MemoryVideoStore()


@pytest.fixture
def queue():
    return MemoryRenderQueue()


@pytest.fixture
def video(service, store, queue, clock):
    return VideoService(service, store, MemoryRenderLog(), queue, clock=clock)


def make_api(service, video, renders_per_hour=3):
    limits = Limits(requests=RateLimiter(100, 60), builds=RateLimiter(10, 3600),
                    subscribes=RateLimiter(5, 3600), renders=RateLimiter(renders_per_hour, 3600))
    return TestClient(create_app(service, limits=limits, video=video))


def test_first_request_queues_one_render_then_waits(service, video, queue):
    api = make_api(service, video)
    first = api.post("/api/video", json=BODY)
    assert first.status_code == 202 and first.json()["status"] == "rendering"
    (name, stats), = queue.renders
    assert name.startswith("videos/rhythmbear1_2024_") and name.endswith(".mp4")
    assert stats["player"]["username"] == "rhythmbear1" and stats["slides"]

    again = api.post("/api/video", json=BODY)  # the page polling
    assert again.status_code == 202 and len(queue.renders) == 1


def test_ready_returns_a_download_link(service, video, queue, store):
    api = make_api(service, video)
    api.post("/api/video", json=BODY)
    store.objects.add(queue.renders[0][0])  # the render service uploaded it
    resp = api.post("/api/video", json=BODY)
    assert resp.status_code == 200
    assert resp.json()["status"] == "ready" and resp.json()["filename"] == "chess-wrapped-rhythmbear1-2024.mp4"
    assert resp.json()["url"].startswith("https://")


def test_a_stuck_render_is_queued_again(service, video, queue, clock):
    api = make_api(service, video)
    api.post("/api/video", json=BODY)
    clock.now += timedelta(minutes=16)  # no file after 15 minutes: treat it as failed
    api.post("/api/video", json=BODY)
    assert len(queue.renders) == 2 and queue.renders[0][0] == queue.renders[1][0]


def test_new_renders_are_rate_limited(service, video, queue, clock):
    api = make_api(service, video, renders_per_hour=1)
    api.post("/api/video", json=BODY)
    clock.now += timedelta(minutes=16)
    resp = api.post("/api/video", json=BODY)
    assert resp.status_code == 429 and "videos" in resp.json()["error"]["message"]
    assert len(queue.renders) == 1


def test_no_games_no_video(service, video, clock):
    clock.now = datetime(2025, 6, 1, tzinfo=timezone.utc)  # the sample has no 2025 games
    resp = make_api(service, video).post("/api/video", json=BODY)
    assert resp.status_code == 400 and resp.json()["error"]["code"] == "no_games"


def test_unknown_user(service, video):
    resp = make_api(service, video).post("/api/video", json={**BODY, "username": "nobody_here"})
    assert resp.status_code == 404


def test_hash_ignores_generated_at():
    a = {"generated_at": "2024-01-01T00:00:00Z", "player": {"username": "u"}, "slides": {"intro": 1}}
    b = {**a, "generated_at": "2024-06-01T00:00:00Z"}
    assert payload_hash(a) == payload_hash(b)
    assert payload_hash(a) != payload_hash({**a, "slides": {"intro": 2}})


def test_render_task_shape():
    class FakeTasks:
        def __init__(self):
            self.calls = []

        def create_task(self, parent, task):
            self.calls.append((parent, task))
            return type("T", (), {"name": f"{parent}/tasks/123"})()

    fake = FakeTasks()
    q = CloudTasksRenderQueue(fake, queue="projects/p/locations/r/queues/render",
                              render_url="https://render.example/", invoker_sa="cw-tasks@p.iam.gserviceaccount.com")
    q.enqueue_render("videos/u_2024_abc.mp4", {"player": {}})
    parent, task = fake.calls[0]
    req = task["http_request"]
    assert parent.endswith("/queues/render") and req["url"] == "https://render.example/render"
    assert req["oidc_token"]["audience"] == "https://render.example"
    assert task["dispatch_deadline"] == {"seconds": 900}
