"""The Saturday email run (on the private worker: POST /internal/weekly).

Cloud Scheduler calls it every hour from Friday to Sunday (UTC). Each call
goes through the active subscribers and handles those who are due: it's
Saturday 08:00 or later where they live, before Monday, and this week isn't
done yet. Saturday in every timezone falls inside that window, and the extra
hours let a failed run catch up.

Per subscriber:
  1. Load what's new since the watermark (or the whole backfill if it never ran).
  2. Build the report for the 7 local days to Friday.
  3. No games: no email (a "quiet" week); 4 quiet weeks in a row mark them
     paused, and the next week with games resumes them.
  4. Send, then record `last_report_week`, so a week is never sent twice.
     Resend also drops a repeat with the same idempotency key.

One subscriber's failure is logged and skipped; the next hourly run retries it.
"""

from __future__ import annotations

import json
import logging
import time
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from datetime import time as dtime
from pathlib import Path
from typing import Callable
from zoneinfo import ZoneInfo

import jsonschema

from chess_pipeline.backfill import run_backfill
from chess_pipeline.extract import ChessComClient
from chess_pipeline.storage import read_fact_games
from chess_pipeline.weekly import build_weekly

from .mailer import Mailer
from .subscriptions import EmailSettings
from .users import GoldStore, UserStore
from .weekly_email import weekly_email

log = logging.getLogger(__name__)

SEND_WEEKDAY, SEND_HOUR = 5, 8  # Saturday 08:00, the subscriber's local time
CATCH_UP = timedelta(hours=40)  # until Monday 00:00 local
PAUSE_AFTER_QUIET_WEEKS = 4
SCHEMA_PATH = Path(__file__).resolve().parents[2] / "pipeline" / "contracts" / "weekly_report.schema.json"


def report_week(now_utc: datetime, tz: str) -> tuple[date, datetime]:
    """The week the latest Saturday email covers: (its last day, a Friday; when it's sent)."""
    zone = ZoneInfo(tz)
    today = now_utc.astimezone(zone).date()
    days_since_friday = (today.weekday() - (SEND_WEEKDAY - 1)) % 7 or 7  # on a Friday: last week's
    week_end = today - timedelta(days=days_since_friday)
    send_at = datetime.combine(week_end + timedelta(days=1), dtime(SEND_HOUR), zone)
    return week_end, send_at


def load_validator() -> jsonschema.Draft202012Validator:
    schema = json.loads(SCHEMA_PATH.read_text())
    return jsonschema.Draft202012Validator(schema, format_checker=jsonschema.FormatChecker())


class WeeklyRunner:
    def __init__(
        self,
        client: ChessComClient,
        users: UserStore,
        gold: GoldStore,
        mailer: Mailer,
        settings: EmailSettings,
        root: str,
        *,
        backfill: Callable[[str], str],
        clock: Callable[[], datetime] = lambda: datetime.now(timezone.utc),
        budget_seconds: float = 600,
        monotonic: Callable[[], float] = time.monotonic,
    ) -> None:
        self._client = client
        self._users = users
        self._gold = gold
        self._mailer = mailer
        self._settings = settings
        self._root = root
        self._backfill = backfill  # BackfillRunner.run
        self._clock = clock
        self._budget = budget_seconds
        self._monotonic = monotonic
        self._validator = load_validator()

    def sweep(self) -> dict[str, int]:
        """Handle every due subscriber; stop starting new ones once the time budget is spent."""
        counts: Counter[str] = Counter()
        started = self._monotonic()
        for doc in self._users.active():
            if self._monotonic() - started > self._budget:
                counts["deferred"] += 1  # the next hourly run picks them up
                continue
            try:
                counts[self.run_user(doc)] += 1
            except Exception:
                log.exception("weekly report failed user=%s", doc.get("username"))
                counts["error"] += 1
        if counts.keys() - {"not_due", "already_done"}:
            log.info("weekly sweep %s", dict(sorted(counts.items())))
        return dict(counts)

    def run_user(self, doc: dict) -> str:
        u, tz = doc["username"], doc["timezone"]
        now = self._clock()
        week_end, send_at = report_week(now, tz)
        if not send_at <= now < send_at + CATCH_UP:
            return "not_due"
        week = week_end.isoformat()
        if doc.get("last_report_week", "") >= week:
            return "already_done"

        # 1. History up to date.
        if doc.get("backfill_status") != "done":
            outcome = self._backfill(u)  # first load never finished (or the task gave up)
            if outcome not in ("done", "already_done"):
                return f"backfill_{outcome}"
            doc = self._users.get(u) or {}
            watermark = doc.get("watermark") or {}
        else:
            result = run_backfill(
                self._client, u, tz, date.fromisoformat(doc["backfill_start"]), self._root,
                watermark=doc.get("watermark"),
            )
            watermark = result.watermark()
            if not self._users.update(u, {"watermark": watermark}):
                self._gold.delete_user(u)  # "delete my data" ran meanwhile
                return "deleted_meanwhile"

        # 2. The report. Skip reading gold when nothing stored is from this week.
        payload = None
        week_start_utc = datetime.combine(week_end - timedelta(days=6), dtime(0), ZoneInfo(tz))
        last_end = watermark.get("last_game_end_utc")
        if last_end and datetime.fromisoformat(last_end) >= week_start_utc:
            fact = read_fact_games(u, self._root)
            if fact is not None:
                payload = build_weekly(fact, u, week_end, tz)
                errors = [e.message for e in self._validator.iter_errors(payload)]
                if errors:
                    raise ValueError(f"weekly payload breaks the contract: {errors[:3]}")

        # 3. Quiet week.
        if payload is None or payload["summary"] is None:
            quiet = doc.get("quiet_weeks", 0) + 1
            fields = {"last_report_week": week, "last_report_status": "quiet", "quiet_weeks": quiet}
            paused_now = quiet >= PAUSE_AFTER_QUIET_WEEKS and not doc.get("paused_at")
            if paused_now:
                fields["paused_at"] = now
            self._users.update(u, fields)
            return "paused" if paused_now else "quiet"

        # 4. Send, unless they unsubscribed while we worked.
        fresh = self._users.get(u)
        if not fresh or fresh.get("status") != "active":
            return "skipped"
        manage = self._settings.link("/api/unsubscribe", u, fresh["unsubscribe_token"])
        self._mailer.send(weekly_email(payload, to=fresh["email"], app_name=self._settings.app_name,
                                       manage_link=manage))
        self._users.update(u, {
            "last_report_week": week, "last_report_status": "sent", "last_report_sent_at": now,
            "quiet_weeks": 0, "paused_at": None,
        })
        log.info("weekly report sent user=%s week=%s games=%d", u, week, payload["summary"]["games"])
        return "sent"
