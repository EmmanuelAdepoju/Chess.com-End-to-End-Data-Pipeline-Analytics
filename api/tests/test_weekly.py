import json
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import httpx
import pytest
from fastapi.testclient import TestClient

from app.mailer import Email, MemoryMailer, ResendMailer
from app.subscriptions import EmailSettings
from app.users import MemoryGoldStore, MemoryUserStore
from app.weekly import WeeklyRunner, report_week
from app.weekly_email import weekly_email, week_label
from app.worker import BackfillRunner, create_worker_app
from chess_pipeline.extract import ChessComClient

from conftest import EXAMPLES

LAGOS = ZoneInfo("Africa/Lagos")
SAT_9AM = datetime(2024, 1, 27, 9, 0, tzinfo=LAGOS)  # covers Sat 20 - Fri 26 Jan 2024
SETTINGS = EmailSettings(app_name="Chess Wrapped", public_base_url="https://wrapped.example.com")


def subscriber(**extra) -> dict:
    return {
        "username": "rhythmbear1", "status": "active", "email": "me@example.com", "timezone": "Africa/Lagos",
        "backfill_start": "2024-01-01", "backfill_status": "pending", "unsubscribe_token": "tok", **extra,
    }


@pytest.fixture
def users():
    store = MemoryUserStore()
    store.put("rhythmbear1", subscriber())
    return store


@pytest.fixture
def mailer():
    return MemoryMailer()


@pytest.fixture
def client(chesscom):
    return ChessComClient(transport=httpx.MockTransport(chesscom), sleep=lambda _: None, max_retries=1)


@pytest.fixture
def make_runner(client, users, mailer, tmp_path, clock):
    def make(store=None, **kw) -> WeeklyRunner:
        store, gold = store or users, MemoryGoldStore()
        backfill = BackfillRunner(client, store, gold, str(tmp_path), clock=clock)
        return WeeklyRunner(client, store, gold, mailer, SETTINGS, str(tmp_path),
                            backfill=backfill.run, clock=clock, **kw)
    return make


def at(clock, local: datetime) -> None:
    clock.now = local.astimezone(timezone.utc)


# ---------------------------------------------------------------- when it's due

@pytest.mark.parametrize("local, due", [
    (datetime(2024, 1, 27, 7, 59), False),  # Saturday, before 08:00
    (datetime(2024, 1, 27, 8, 0), True),
    (datetime(2024, 1, 28, 23, 59), True),  # Sunday: still catching up
    (datetime(2024, 1, 29, 0, 0), False),  # Monday: too late, wait for next week
    (datetime(2024, 1, 26, 12, 0), False),  # Friday: the week isn't over
])
def test_due_window(local, due):
    now = local.replace(tzinfo=LAGOS).astimezone(timezone.utc)
    week_end, send_at = report_week(now, "Africa/Lagos")
    assert week_end.weekday() == 4  # a Friday
    assert (send_at <= now < send_at + timedelta(hours=40)) is due


@pytest.mark.parametrize("tz", ["Pacific/Kiritimati", "Asia/Tokyo", "Africa/Lagos", "America/Sao_Paulo",
                                "Pacific/Pago_Pago", "Etc/GMT+12"])
def test_every_timezone_is_due_while_the_scheduler_runs(tz):
    # Cloud Scheduler runs hourly on Fri, Sat and Sun UTC (infra/worker.tf).
    _, send_at = report_week(datetime(2024, 1, 31, tzinfo=timezone.utc), tz)
    assert send_at.astimezone(timezone.utc).weekday() in (4, 5, 6)


def test_week_label():
    assert week_label("2024-01-20", "2024-01-26") == "20–26 Jan 2024"
    assert week_label("2024-01-27", "2024-02-02") == "27 Jan – 2 Feb 2024"
    assert week_label("2023-12-30", "2024-01-05") == "30 Dec 2023 – 5 Jan 2024"


# ---------------------------------------------------------------- the run

def test_sends_once_per_week(make_runner, users, mailer, clock, chesscom):
    at(clock, SAT_9AM)
    runner = make_runner()

    assert runner.sweep() == {"sent": 1}  # backfill pending: loaded inline first
    (email,) = mailer.outbox
    assert email.to == "me@example.com"
    assert email.subject == "Your week: 183 games. New bullet peak: 600."
    link = "https://wrapped.example.com/api/unsubscribe?u=rhythmbear1&t=tok"
    assert email.headers["List-Unsubscribe"] == f"<{link}>"
    assert link.replace("&", "&amp;") in email.html and link in email.text
    assert email.idempotency_key == "weekly/rhythmbear1/2024-01-26"
    doc = users.get("rhythmbear1")
    assert doc["last_report_week"] == "2024-01-26" and doc["last_report_status"] == "sent"
    assert doc["backfill_status"] == "done"

    calls = len(chesscom.calls)
    clock.now += timedelta(hours=1)
    assert runner.sweep() == {"already_done": 1}
    assert len(mailer.outbox) == 1 and len(chesscom.calls) == calls  # no Chess.com traffic either


def test_refreshes_from_the_watermark(make_runner, users, mailer, clock, chesscom):
    at(clock, SAT_9AM)
    make_runner().sweep()
    users.update("rhythmbear1", {"last_report_week": "2024-01-19"})  # pretend last week's run
    chesscom.calls.clear()
    assert make_runner().sweep() == {"sent": 1}
    assert [c.rsplit("/", 1)[-1] for c in chesscom.calls] == ["archives", "01"]  # only the watermark month


def test_not_due_touches_nothing(make_runner, mailer, clock, chesscom):
    at(clock, datetime(2024, 1, 26, 12, 0, tzinfo=LAGOS))
    assert make_runner().sweep() == {"not_due": 1}
    assert chesscom.calls == [] and mailer.outbox == []


def test_quiet_weeks_pause_and_games_resume(make_runner, users, mailer, clock):
    at(clock, datetime(2024, 3, 2, 9, 0, tzinfo=LAGOS))  # the sample has no March games
    runner = make_runner()
    outcomes = []
    for _ in range(4):
        outcomes.append(runner.run_user(users.get("rhythmbear1")))
        clock.now += timedelta(days=7)
    assert outcomes == ["quiet", "quiet", "quiet", "paused"]
    assert mailer.outbox == []
    doc = users.get("rhythmbear1")
    assert doc["quiet_weeks"] == 4 and doc["paused_at"] is not None

    users.update("rhythmbear1", {"last_report_week": "2024-01-19"})
    at(clock, SAT_9AM)  # a week with games
    assert runner.run_user(users.get("rhythmbear1")) == "sent"
    doc = users.get("rhythmbear1")
    assert doc["quiet_weeks"] == 0 and doc["paused_at"] is None


def test_one_failure_does_not_stop_the_rest(make_runner, users, mailer, clock):
    # "ghost" isn't on Chess.com any more: its refresh fails, rhythmbear1 still gets the email.
    users.put("ghost", subscriber(username="ghost", backfill_status="done", watermark={}))
    users.put("rhythmbear1", users.docs.pop("rhythmbear1"))  # ghost first
    at(clock, SAT_9AM)
    assert make_runner().sweep() == {"error": 1, "sent": 1}
    assert [e.to for e in mailer.outbox] == ["me@example.com"]


def test_no_email_if_unsubscribed_meanwhile(make_runner, users, mailer, clock):
    class Flips(MemoryUserStore):
        def get(self, username):
            doc = super().get(username)
            if doc and doc.get("backfill_status") == "done":
                doc["status"] = "unsubscribed"  # lands after the backfill, before sending
            return doc
    flips = Flips()
    flips.docs = users.docs
    at(clock, SAT_9AM)
    assert make_runner(store=flips).sweep() == {"skipped": 1}
    assert mailer.outbox == []


def test_time_budget_defers_the_rest(make_runner, users, clock):
    users.put("second", subscriber(username="second"))
    ticks = iter([0, 0, 999])
    at(clock, datetime(2024, 1, 26, 12, 0, tzinfo=LAGOS))
    runner = make_runner(budget_seconds=600, monotonic=lambda: next(ticks))
    assert runner.sweep() == {"not_due": 1, "deferred": 1}


def test_worker_endpoint(make_runner, client, users, tmp_path, clock):
    at(clock, SAT_9AM)
    weekly = make_runner()
    app = create_worker_app(BackfillRunner(client, users, MemoryGoldStore(), str(tmp_path)), weekly)
    resp = TestClient(app).post("/internal/weekly")
    assert resp.status_code == 200 and resp.json() == {"result": {"sent": 1}}


# ---------------------------------------------------------------- the email

def test_email_escapes_and_renders_the_contract_example():
    payload = json.loads((EXAMPLES / "weekly" / "quiet.json").read_text())
    payload["summary"]["insight"]["text"] = "<b>hi</b>"
    email = weekly_email(payload, to="a@b.co", app_name="Chess Wrapped", manage_link="https://x/?u=a&t=b")
    assert "<b>hi</b>" not in email.html and "&lt;b&gt;hi&lt;/b&gt;" in email.html
    assert "Best opening" not in email.text  # null openings are skipped, not shown empty
    assert email.headers["List-Unsubscribe-Post"] == "List-Unsubscribe=One-Click"


def test_resend_gets_the_idempotency_key():
    seen = {}

    def handler(request):
        seen.update(request.headers)
        seen["body"] = json.loads(request.content)
        return httpx.Response(200, json={"id": "abc"})

    mailer = ResendMailer("key", "Chess Wrapped <x@y.z>", transport=httpx.MockTransport(handler))
    mailer.send(Email(to="a@b.co", subject="s", html="h", text="t", headers={"List-Unsubscribe": "<u>"},
                      idempotency_key="weekly/a/2024-01-26"))
    assert seen["idempotency-key"] == "weekly/a/2024-01-26"
    assert seen["body"]["headers"] == {"List-Unsubscribe": "<u>"}
