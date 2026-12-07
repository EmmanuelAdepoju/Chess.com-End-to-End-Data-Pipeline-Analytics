import pytest
from fastapi.testclient import TestClient
from starlette.requests import Request

from app.main import Limits, create_app
from app.ratelimit import FIREBASE_HOSTING_NETS, RateLimited, RateLimiter, client_ip


class FakeClock:
    def __init__(self) -> None:
        self.t = 1000.0

    def __call__(self) -> float:
        return self.t


# ---------------------------------------------------------------- token bucket

def test_bucket_allows_capacity_then_refills():
    clock = FakeClock()
    limit = RateLimiter(3, 60, clock=clock)  # 3 per minute: one token every 20 s
    for _ in range(3):
        limit.take("a")
    with pytest.raises(RateLimited) as e:
        limit.take("a")
    assert e.value.retry_after == pytest.approx(20)

    clock.t += 20
    limit.take("a")  # one token back
    with pytest.raises(RateLimited):
        limit.take("a")


def test_buckets_are_per_key():
    limit = RateLimiter(1, 60, clock=FakeClock())
    limit.take("a")
    limit.take("b")
    with pytest.raises(RateLimited):
        limit.take("a")


def test_forgets_least_recent_keys_beyond_max():
    limit = RateLimiter(1, 3600, max_keys=2, clock=FakeClock())
    limit.take("a")
    limit.take("b")
    limit.take("c")  # evicts "a"
    limit.take("a")  # fresh bucket again
    with pytest.raises(RateLimited):
        limit.take("c")


# ---------------------------------------------------------------- client IP

def _request(xff: str | None) -> Request:
    headers = [(b"x-forwarded-for", xff.encode())] if xff is not None else []
    return Request({"type": "http", "headers": headers, "client": ("10.0.0.9", 1234)})


@pytest.mark.parametrize("xff, hops, ip", [
    ("203.0.113.7", 1, "203.0.113.7"),                    # Cloud Run appended the caller
    ("6.6.6.6, 203.0.113.7", 1, "203.0.113.7"),           # spoofed left entry ignored
    ("6.6.6.6, 203.0.113.7, 35.1.2.3", 2, "203.0.113.7"),  # one more proxy in front
    (None, 1, "10.0.0.9"),                                 # no header: socket peer
    ("203.0.113.7", 0, "10.0.0.9"),                        # hops=0: don't trust the header
])
def test_client_ip(xff, hops, ip):
    assert client_ip(_request(xff), hops) == ip


@pytest.mark.parametrize("xff, ip", [
    ("203.0.113.7, 142.250.32.105", "203.0.113.7"),       # via Firebase Hosting
    ("203.0.113.7, 66.249.93.10", "203.0.113.7"),         # another Hosting range
    ("6.6.6.6, 203.0.113.7", "203.0.113.7"),              # direct: the left entry is still ignored
    ("142.250.32.105", "142.250.32.105"),                 # nothing left of the proxy: keep it
    ("6.6.6.6, 142.250.1.1, 203.0.113.7", "203.0.113.7"),  # a Google address the caller wrote is ignored
    ("garbage, 203.0.113.7", "203.0.113.7"),
])
def test_client_ip_behind_firebase_hosting(xff, ip):
    assert client_ip(_request(xff), 1, FIREBASE_HOSTING_NETS) == ip


# ---------------------------------------------------------------- endpoint

BODY = {"username": "rhythmbear1", "tz": "Africa/Lagos"}


def _api(service, requests_per_min=20, builds_per_hour=10, clock=None):
    clock = clock or FakeClock()
    limits = Limits(
        requests=RateLimiter(requests_per_min, 60, clock=clock),
        builds=RateLimiter(builds_per_hour, 3600, clock=clock),
        subscribes=RateLimiter(5, 3600, clock=clock),
    )
    return TestClient(create_app(service, limits))


def test_request_limit_returns_429(service):
    api = _api(service, requests_per_min=3)
    headers = {"x-forwarded-for": "203.0.113.7"}
    codes = [api.post("/api/wrapped", json=BODY, headers=headers).status_code for _ in range(4)]
    assert codes == [200, 200, 200, 429]
    resp = api.post("/api/wrapped", json=BODY, headers=headers)
    assert resp.json()["error"]["code"] == "rate_limited"
    assert int(resp.headers["retry-after"]) >= 1

    other = api.post("/api/wrapped", json=BODY, headers={"x-forwarded-for": "198.51.100.1"})
    assert other.status_code == 200  # another client is unaffected


def test_spoofed_forwarded_for_does_not_dodge_the_limit(service):
    api = _api(service, requests_per_min=2)
    codes = [
        api.post("/api/wrapped", json=BODY, headers={"x-forwarded-for": f"6.6.6.{i}, 203.0.113.7"}).status_code
        for i in range(3)
    ]
    assert codes == [200, 200, 429]


def test_build_limit_counts_only_cache_misses(service, clock):
    api = _api(service, builds_per_hour=1)
    headers = {"x-forwarded-for": "203.0.113.7"}
    assert api.post("/api/wrapped", json=BODY, headers=headers).headers["x-wrapped-cache"] == "miss"
    # Cached: still served even though the build budget is spent.
    assert api.post("/api/wrapped", json=BODY, headers=headers).status_code == 200
    # Another timezone needs a fresh build: limited.
    resp = api.post("/api/wrapped", json={**BODY, "tz": "UTC"}, headers=headers)
    assert resp.status_code == 429


def test_health_is_not_limited(service):
    api = _api(service, requests_per_min=1)
    assert all(api.get("/api/health").status_code == 200 for _ in range(5))
