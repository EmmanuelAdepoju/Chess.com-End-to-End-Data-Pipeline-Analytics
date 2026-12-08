from datetime import datetime, timedelta, timezone

import pytest

from app import wrapped as wrapped_module
from app.cache import CacheEntry, FirestoreCache
from app.wrapped import wrapped_year

BODY = {"username": "Rhythmbear1", "tz": "Africa/Lagos"}


def test_health(api):
    assert api.get("/api/health").json() == {"status": "ok"}


def test_builds_the_same_wrapped_as_the_contract_example(api, chesscom, full_example):
    chesscom.months = (1, 2, 3, 4)  # full.json is built from these archive months
    resp = api.post("/api/wrapped", json=BODY)
    assert resp.status_code == 200
    assert resp.headers["x-wrapped-cache"] == "miss"
    payload = resp.json()
    assert payload["player"] == full_example["player"]
    assert payload["slides"] == full_example["slides"]


def test_second_request_is_served_from_cache(api, chesscom):
    api.post("/api/wrapped", json=BODY)
    calls = len(chesscom.calls)
    resp = api.post("/api/wrapped", json={"username": "rhythmbear1", "tz": "Africa/Lagos"})
    assert resp.headers["x-wrapped-cache"] == "hit"
    assert len(chesscom.calls) == calls  # no Chess.com traffic


def test_cache_expires_after_ttl(api, chesscom, clock):
    api.post("/api/wrapped", json=BODY)
    clock.now += timedelta(hours=25)
    assert api.post("/api/wrapped", json=BODY).headers["x-wrapped-cache"] == "miss"


def test_other_timezone_is_a_cache_miss(api):
    api.post("/api/wrapped", json=BODY)
    resp = api.post("/api/wrapped", json={**BODY, "tz": "America/New_York"})
    assert resp.headers["x-wrapped-cache"] == "miss"
    assert resp.json()["player"]["timezone"] == "America/New_York"


def test_stale_contract_version_is_a_cache_miss(api, cache):
    api.post("/api/wrapped", json=BODY)
    old = cache.get("rhythmbear1_2024")
    cache.put("rhythmbear1_2024", CacheEntry(**{**old.__dict__, "contract_version": "0.9.0"}))
    assert api.post("/api/wrapped", json=BODY).headers["x-wrapped-cache"] == "miss"


def test_year_with_no_games_returns_null_slides(api, clock):
    clock.now = datetime(2025, 6, 1, tzinfo=timezone.utc)
    payload = api.post("/api/wrapped", json=BODY).json()
    assert payload["player"]["year"] == 2025
    assert payload["slides"] is None


# ---------------------------------------------------------------- errors

def test_unknown_user_is_404(api):
    resp = api.post("/api/wrapped", json={"username": "nobody-here", "tz": "UTC"})
    assert resp.status_code == 404
    assert resp.json()["error"]["code"] == "user_not_found"


def test_chesscom_down_is_503(api, chesscom):
    chesscom.down = True
    resp = api.post("/api/wrapped", json=BODY)
    assert resp.status_code == 503
    assert resp.json()["error"]["code"] == "chesscom_unavailable"
    assert resp.headers["retry-after"] == "60"


@pytest.mark.parametrize("body, code", [
    ({"username": "rhythmbear1", "tz": "Mars/Olympus"}, "invalid_timezone"),
    ({"username": "../etc/passwd", "tz": "UTC"}, "invalid_username"),
    ({"username": "", "tz": "UTC"}, "bad_request"),
    ({"tz": "UTC"}, "bad_request"),
])
def test_bad_input_is_400(api, body, code):
    resp = api.post("/api/wrapped", json=body)
    assert resp.status_code == 400
    assert resp.json()["error"]["code"] == code


def test_contract_violation_fails_closed_and_is_not_cached(api, cache, monkeypatch):
    monkeypatch.setattr(wrapped_module, "build_wrapped", lambda *a, **k: {"slides": "nope"})
    resp = api.post("/api/wrapped", json=BODY)
    assert resp.status_code == 500
    assert resp.json()["error"]["code"] == "internal"
    assert cache.get("rhythmbear1_2024") is None


def test_cache_failures_dont_fail_the_request(api, cache, monkeypatch):
    def boom(*_):
        raise RuntimeError("firestore down")
    monkeypatch.setattr(cache, "get", boom)
    monkeypatch.setattr(cache, "put", boom)
    assert api.post("/api/wrapped", json=BODY).status_code == 200


# ---------------------------------------------------------------- which year

@pytest.mark.parametrize("now, tz, year", [
    ("2025-01-15T12:00:00+00:00", "UTC", 2024),             # January: last year
    ("2025-01-31T22:59:00+00:00", "Africa/Lagos", 2024),    # 23:59 on 31 Jan in Lagos
    ("2025-01-31T23:30:00+00:00", "Africa/Lagos", 2025),    # already 1 Feb in Lagos
    ("2025-02-01T03:00:00+00:00", "America/New_York", 2024),  # still 31 Jan in New York
    ("2025-12-31T12:00:00+00:00", "UTC", 2025),
])
def test_wrapped_year_uses_local_date(now, tz, year):
    assert wrapped_year(datetime.fromisoformat(now), tz) == year


# ---------------------------------------------------------------- Firestore cache

class FakeSnap:
    def __init__(self, data):
        self.exists, self._data = data is not None, data

    def to_dict(self):
        return dict(self._data)


class FakeCollection:
    def __init__(self):
        self.docs = {}

    def document(self, key):
        col = self

        class Ref:
            def get(self):
                return FakeSnap(col.docs.get(key))

            def set(self, data):
                col.docs[key] = data

        return Ref()


def test_firestore_cache_round_trip():
    collection = FakeCollection()
    fs = type("FS", (), {"collection": lambda self, name: collection})()
    cache = FirestoreCache(fs)

    created = datetime(2024, 6, 1, tzinfo=timezone.utc)
    entry = CacheEntry("u", 2024, "UTC", "1.0.0", created, {"slides": {"intro": {"games_played": 7}}})
    cache.put("u_2024", entry)
    doc = collection.docs["u_2024"]
    assert doc["games"] == 7
    assert doc["expire_at"] == created + timedelta(days=30)
    assert isinstance(doc["payload"], str)
    assert cache.get("u_2024") == entry
    assert cache.get("missing") is None

    collection.docs["old"] = {k: v for k, v in doc.items() if k != "payload"}  # pre-payload doc
    assert cache.get("old") is None


# ---------------------------------------------------------------- C5: errors and logging

def test_unexpected_errors_return_json_500(service, monkeypatch):
    from fastapi.testclient import TestClient

    from app.main import create_app

    monkeypatch.setattr(service, "get", lambda *a: 1 / 0)
    client = TestClient(create_app(service), raise_server_exceptions=False)
    resp = client.post("/api/wrapped", json=BODY)
    assert resp.status_code == 500
    assert resp.json()["error"]["code"] == "internal"


def test_cloud_run_log_format():
    import json
    import logging

    from app.logging_setup import ERROR_EVENT, CloudRunFormatter

    fmt = CloudRunFormatter()
    info = json.loads(fmt.format(logging.makeLogRecord({"name": "app.wrapped", "msg": "built %s", "args": ("x",), "levelname": "INFO", "levelno": 20})))
    assert info == {"severity": "INFO", "message": "built x", "logger": "app.wrapped"}

    try:
        1 / 0
    except ZeroDivisionError:
        import sys
        rec = logging.makeLogRecord({"msg": "boom", "levelname": "ERROR", "levelno": 40, "exc_info": sys.exc_info()})
    err = json.loads(fmt.format(rec))
    assert err["severity"] == "ERROR" and err["@type"] == ERROR_EVENT
    assert "ZeroDivisionError" in err["message"] and "reportLocation" in err["context"]


def test_last_year_on_request(api, clock):
    # June 2025: the default is 2025; 2024 is allowed (the empty state's "see last year" button).
    clock.now = datetime(2025, 6, 1, tzinfo=timezone.utc)
    resp = api.post("/api/wrapped", json={"username": "rhythmbear1", "tz": "Africa/Lagos", "year": 2024})
    assert resp.status_code == 200 and resp.json()["player"]["year"] == 2024
    assert resp.json()["slides"]["intro"]["games_played"] > 0


@pytest.mark.parametrize("year", [2023, 2026])
def test_other_years_are_refused(api, clock, year):
    clock.now = datetime(2025, 6, 1, tzinfo=timezone.utc)
    resp = api.post("/api/wrapped", json={"username": "rhythmbear1", "tz": "UTC", "year": year})
    assert resp.status_code == 400 and resp.json()["error"]["code"] == "invalid_year"
