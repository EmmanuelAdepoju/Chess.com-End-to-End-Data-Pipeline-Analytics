import re
from datetime import date, timedelta
from urllib.parse import parse_qs, urlparse

import httpx
import pytest
from fastapi.testclient import TestClient

from app.mailer import Email, MailError, MemoryMailer, ResendMailer
from app.main import Limits, create_app
from app.ratelimit import RateLimiter
from app.subscriptions import EmailSettings, SubscriptionService
from app.users import MemoryGoldStore, MemoryUserStore, gold_prefix
from chess_pipeline.extract import ChessComClient

BODY = {"username": "Rhythmbear1", "email": "Me@Example.com", "tz": "Africa/Lagos"}


@pytest.fixture
def users():
    return MemoryUserStore()


@pytest.fixture
def gold():
    return MemoryGoldStore()


@pytest.fixture
def mailer():
    return MemoryMailer()


@pytest.fixture
def subs(chesscom, users, gold, mailer, clock):
    client = ChessComClient(transport=httpx.MockTransport(chesscom), sleep=lambda _: None, max_retries=1)
    return SubscriptionService(client, users, gold, mailer, EmailSettings("Chess Wrapped", "https://w.example"),
                               clock=clock)


def _limits(subscribes=5):
    return Limits(requests=RateLimiter(100, 60), builds=RateLimiter(10, 3600), subscribes=RateLimiter(subscribes, 3600))


@pytest.fixture
def api(service, subs):
    return TestClient(create_app(service, _limits(), subs))


def _link(email: Email) -> tuple[str, str, str]:
    url = re.search(r"https://w\.example/api/confirm\?\S+", email.text).group(0)
    q = parse_qs(urlparse(url).query)
    return url, q["u"][0], q["t"][0]


def _subscribe_and_confirm(api, mailer):
    assert api.post("/api/subscribe", json=BODY).status_code == 202
    _, u, t = _link(mailer.outbox[-1])
    return api.post("/api/confirm", data={"u": u, "t": t})


# ---------------------------------------------------------------- subscribe + confirm

def test_full_double_opt_in(api, users, mailer, clock):
    resp = api.post("/api/subscribe", json=BODY)
    assert resp.status_code == 202 and resp.json()["status"] == "check_inbox"

    doc = users.get("rhythmbear1")
    assert doc["status"] == "pending" and doc["pending_email"] == "me@example.com"
    assert "email" not in doc  # nothing confirmed yet

    email = mailer.outbox[-1]
    assert email.to == "me@example.com"
    url, u, t = _link(email)
    assert t not in str(doc)  # only the hash is stored
    assert url in email.html.replace("&amp;", "&")

    page = api.get("/api/confirm", params={"u": u, "t": t})
    assert page.status_code == 200 and 'action="/api/confirm"' in page.text
    assert users.get("rhythmbear1")["status"] == "pending"  # opening the link alone changes nothing

    done = api.post("/api/confirm", data={"u": u, "t": t})
    assert done.status_code == 200 and "You're in" in done.text
    doc = users.get("rhythmbear1")
    assert doc["status"] == "active" and doc["email"] == "me@example.com" and doc["timezone"] == "Africa/Lagos"
    assert doc["backfill_status"] == "pending"
    assert doc["backfill_start"] == "2024-01-01"  # clock is 1 June 2024
    assert doc["unsubscribe_token"] and "confirm_token_hash" not in doc

    assert api.post("/api/confirm", data={"u": u, "t": t}).status_code == 400  # single use


@pytest.mark.parametrize("body, code, status", [
    ({**BODY, "email": "not-an-email"}, "invalid_email", 400),
    ({**BODY, "username": "nobody-here"}, "user_not_found", 404),
    ({**BODY, "tz": "Nowhere/Land"}, "invalid_timezone", 400),
    ({"username": "x", "tz": "UTC"}, "bad_request", 400),
])
def test_subscribe_rejects_bad_input(api, mailer, body, code, status):
    resp = api.post("/api/subscribe", json=body)
    assert resp.status_code == status and resp.json()["error"]["code"] == code
    assert mailer.outbox == []


def test_wrong_or_expired_token(api, mailer, clock):
    api.post("/api/subscribe", json=BODY)
    _, u, t = _link(mailer.outbox[-1])
    assert api.post("/api/confirm", data={"u": u, "t": t + "x"}).status_code == 400
    assert api.post("/api/confirm", data={"u": "../etc", "t": t}).status_code == 400
    clock.now += timedelta(hours=49)
    assert api.post("/api/confirm", data={"u": u, "t": t}).status_code == 400


def test_no_resend_within_cooldown(api, mailer, clock):
    api.post("/api/subscribe", json=BODY)
    api.post("/api/subscribe", json=BODY)
    assert len(mailer.outbox) == 1
    clock.now += timedelta(minutes=11)
    api.post("/api/subscribe", json=BODY)
    assert len(mailer.outbox) == 2


def test_new_email_needs_confirming_before_it_replaces_the_old(api, users, mailer):
    _subscribe_and_confirm(api, mailer)
    resp = api.post("/api/subscribe", json={**BODY, "email": "new@example.com"})
    assert resp.status_code == 202 and resp.json()["status"] == "check_inbox"  # same reply as a new signup
    doc = users.get("rhythmbear1")
    assert doc["status"] == "active" and doc["email"] == "me@example.com"
    assert doc["pending_email"] == "new@example.com"

    _, u, t = _link(mailer.outbox[-1])
    api.post("/api/confirm", data={"u": u, "t": t})
    assert users.get("rhythmbear1")["email"] == "new@example.com"


def test_already_subscribed_sends_nothing(api, mailer):
    _subscribe_and_confirm(api, mailer)
    sent = len(mailer.outbox)
    resp = api.post("/api/subscribe", json=BODY)
    assert resp.status_code == 202 and len(mailer.outbox) == sent


def test_subscribe_rate_limit(service, subs):
    api = TestClient(create_app(service, _limits(subscribes=2), subs))
    codes = [api.post("/api/subscribe", json={**BODY, "email": f"a{i}@example.com"}).status_code for i in range(3)]
    assert codes == [202, 202, 429]


def test_mail_failure_is_503(service, chesscom, users, gold, clock):
    class Broken:
        def send(self, _):
            raise MailError("down")

    client = ChessComClient(transport=httpx.MockTransport(chesscom), sleep=lambda _: None)
    subs = SubscriptionService(client, users, gold, Broken(), EmailSettings("CW", "https://w.example"), clock=clock)
    resp = TestClient(create_app(service, _limits(), subs)).post("/api/subscribe", json=BODY)
    assert resp.status_code == 503 and resp.json()["error"]["code"] == "email_unavailable"
    assert "confirm_sent_at" not in users.get("rhythmbear1")  # an immediate retry will send


def test_retry_after_mail_failure_sends(service, chesscom, users, gold, clock):
    class FlakyOnce(MemoryMailer):
        failed = False

        def send(self, email):
            if not self.failed:
                self.failed = True
                raise MailError("blip")
            return super().send(email)

    mailer = FlakyOnce()
    client = ChessComClient(transport=httpx.MockTransport(chesscom), sleep=lambda _: None)
    subs = SubscriptionService(client, users, gold, mailer, EmailSettings("CW", "https://w.example"), clock=clock)
    api = TestClient(create_app(service, _limits(), subs))
    assert api.post("/api/subscribe", json=BODY).status_code == 503
    assert api.post("/api/subscribe", json=BODY).status_code == 202
    assert len(mailer.outbox) == 1


# ---------------------------------------------------------------- unsubscribe + delete

def test_unsubscribe_via_page(api, users, mailer, subs):
    _subscribe_and_confirm(api, mailer)
    token = users.get("rhythmbear1")["unsubscribe_token"]
    link = subs.unsubscribe_link("rhythmbear1", token)
    q = parse_qs(urlparse(link).query)

    page = api.get("/api/unsubscribe", params={"u": q["u"][0], "t": q["t"][0]})
    assert 'action="/api/unsubscribe"' in page.text and 'action="/api/delete-my-data"' in page.text
    assert users.get("rhythmbear1")["status"] == "active"

    assert api.post("/api/unsubscribe", data={"u": "rhythmbear1", "t": token}).status_code == 200
    assert users.get("rhythmbear1")["status"] == "unsubscribed"
    assert api.post("/api/unsubscribe", data={"u": "rhythmbear1", "t": "wrong"}).status_code == 400


def test_one_click_unsubscribe(api, users, mailer):
    """RFC 8058: the mail client POSTs List-Unsubscribe=One-Click to the URL with the token in the query."""
    _subscribe_and_confirm(api, mailer)
    token = users.get("rhythmbear1")["unsubscribe_token"]
    resp = api.post(f"/api/unsubscribe?u=rhythmbear1&t={token}", content="List-Unsubscribe=One-Click",
                    headers={"content-type": "application/x-www-form-urlencoded"})
    assert resp.status_code == 200 and users.get("rhythmbear1")["status"] == "unsubscribed"


def test_resubscribe_after_unsubscribe(api, users, mailer):
    _subscribe_and_confirm(api, mailer)
    token = users.get("rhythmbear1")["unsubscribe_token"]
    api.post("/api/unsubscribe", data={"u": "rhythmbear1", "t": token})
    _subscribe_and_confirm(api, mailer)
    doc = users.get("rhythmbear1")
    assert doc["status"] == "active" and "unsubscribed_at" not in doc and doc["unsubscribe_token"] == token


def test_delete_my_data(api, users, gold, mailer):
    _subscribe_and_confirm(api, mailer)
    gold.objects |= {f"{gold_prefix('rhythmbear1')}year=2024/month=01/games.parquet",
                     f"{gold_prefix('someoneelse')}year=2024/month=01/games.parquet"}
    token = users.get("rhythmbear1")["unsubscribe_token"]
    resp = api.post("/api/delete-my-data", data={"u": "rhythmbear1", "t": token})
    assert resp.status_code == 200 and "Deleted" in resp.text
    assert users.get("rhythmbear1") is None
    assert gold.objects == {f"{gold_prefix('someoneelse')}year=2024/month=01/games.parquet"}


def test_pages_escape_input(api):
    page = api.get("/api/confirm", params={"u": "<script>x</script>", "t": '"><img>'})
    assert "<script>" not in page.text and '"><img>' not in page.text


# ---------------------------------------------------------------- Resend client

def test_resend_request_shape():
    seen = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json={"id": "abc"})

    m = ResendMailer("re_test", "CW <hi@w.example>", transport=httpx.MockTransport(handler))
    assert m.send(Email("a@b.co", "S", "<p>h</p>", "t", {"List-Unsubscribe": "<x>"})) == "abc"
    req = seen[0]
    assert req.url == "https://api.resend.com/emails"
    assert req.headers["authorization"] == "Bearer re_test"
    import json
    body = json.loads(req.content)
    assert body == {"from": "CW <hi@w.example>", "to": ["a@b.co"], "subject": "S", "html": "<p>h</p>",
                    "text": "t", "headers": {"List-Unsubscribe": "<x>"}}


def test_resend_errors_raise():
    m = ResendMailer("k", "f", transport=httpx.MockTransport(lambda r: httpx.Response(403, json={"message": "no"})))
    with pytest.raises(MailError):
        m.send(Email("a@b.co", "S", "h", "t"))
