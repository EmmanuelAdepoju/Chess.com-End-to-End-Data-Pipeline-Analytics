"""Weekly-email subscriptions: subscribe -> confirm (double opt-in) -> unsubscribe / delete.

users/<username>:
  status            pending | active | unsubscribed
  email, timezone   the confirmed values (absent until first confirmation)
  pending_email, pending_timezone, confirm_token_hash, confirm_expires_at, confirm_sent_at
                    an unconfirmed (re)subscription; the token itself is only in the email
  unsubscribe_token the bearer secret in every email's unsubscribe link
  created_at, subscribed_at, unsubscribed_at
  backfill_start    first day of history to load (chess_pipeline.backfill)
  backfill_status   pending -> (B4 worker) done
  watermark         set by the backfill / weekly job

Responses never reveal whether a username is already subscribed.
"""

from __future__ import annotations

import hashlib
import hmac
import html
import logging
import re
import secrets
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Callable
from urllib.parse import urlencode
from zoneinfo import ZoneInfo

from chess_pipeline.backfill import backfill_start
from chess_pipeline.extract import ChessComClient, PlayerNotFound, normalise_username

from .mailer import Email, Mailer
from .tasks import TaskQueue
from .users import GoldStore, UserStore
from .wrapped import validate_timezone

log = logging.getLogger(__name__)

CONFIRM_TTL = timedelta(hours=48)
RESEND_COOLDOWN = timedelta(minutes=10)
_EMAIL_RE = re.compile(r"^[^@\s]{1,64}@[^@\s]+\.[^@\s]{2,}$")


class InvalidEmail(ValueError):
    pass


class InvalidToken(Exception):
    """Link is wrong, expired, or already used."""


def normalise_email(email: str) -> str:
    e = email.strip().lower()
    if len(e) > 254 or not _EMAIL_RE.match(e):
        raise InvalidEmail(email)
    return e


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


@dataclass(frozen=True)
class EmailSettings:
    app_name: str
    public_base_url: str  # links in emails point here, e.g. https://wrapped.example.com

    def link(self, path: str, username: str, token: str) -> str:
        return f"{self.public_base_url.rstrip('/')}{path}?{urlencode({'u': username, 't': token})}"


class SubscriptionService:
    def __init__(
        self,
        client: ChessComClient,
        users: UserStore,
        gold: GoldStore,
        mailer: Mailer,
        settings: EmailSettings,
        *,
        queue: TaskQueue | None = None,
        clock: Callable[[], datetime] = lambda: datetime.now(timezone.utc),
    ) -> None:
        self._client = client
        self._users = users
        self._gold = gold
        self._mailer = mailer
        self._settings = settings
        self._queue = queue
        self._clock = clock

    # ------------------------------------------------------------ subscribe

    def subscribe(self, username: str, email: str, tz: str) -> None:
        """Start (or restart) double opt-in. Silent no-op when there's nothing to send."""
        username = normalise_username(username)
        email = normalise_email(email)
        tz = validate_timezone(tz)
        if not self._client.player_exists(username):
            raise PlayerNotFound(username)

        now = self._clock()
        doc = self._users.get(username) or {"username": username, "status": "pending", "created_at": now}

        if doc.get("status") == "active" and doc.get("email") == email and doc.get("timezone") == tz:
            return  # already subscribed with these details
        sent_at = doc.get("confirm_sent_at")
        if doc.get("pending_email") == email and sent_at and now - sent_at < RESEND_COOLDOWN:
            return  # a confirmation for this address just went out

        token = secrets.token_urlsafe(32)
        doc.update({
            "pending_email": email,
            "pending_timezone": tz,
            "confirm_token_hash": _hash(token),
            "confirm_expires_at": now + CONFIRM_TTL,
            "confirm_sent_at": now,
        })
        self._users.put(username, doc)
        try:
            self._mailer.send(self._confirm_email(username, email, token))
        except Exception:
            # Nothing went out, so don't let the resend cooldown block a retry.
            doc.pop("confirm_sent_at", None)
            self._users.put(username, doc)
            raise
        log.info("confirmation sent user=%s status=%s", username, doc["status"])

    # ------------------------------------------------------------ confirm

    def confirm(self, username: str, token: str) -> dict:
        username = self._username_or_invalid(username)
        doc = self._users.get(username)
        if (
            not doc
            or not doc.get("confirm_token_hash")
            or not hmac.compare_digest(doc["confirm_token_hash"], _hash(token))
            or self._clock() > doc["confirm_expires_at"]
        ):
            raise InvalidToken(username)

        now = self._clock()
        first_activation = doc.get("status") != "active"
        doc["email"] = doc.pop("pending_email")
        doc["timezone"] = doc.pop("pending_timezone")
        for k in ("confirm_token_hash", "confirm_expires_at", "confirm_sent_at"):
            doc.pop(k, None)
        doc["status"] = "active"
        doc.setdefault("unsubscribe_token", secrets.token_urlsafe(32))
        if first_activation:
            doc["subscribed_at"] = now
            doc.pop("unsubscribed_at", None)
            local_today = now.astimezone(ZoneInfo(doc["timezone"])).date()
            doc["backfill_start"] = backfill_start(local_today).isoformat()
            if doc.get("backfill_status") != "done":
                doc["backfill_status"] = "pending"  # picked up by the backfill worker (B4)
        self._users.put(username, doc)
        log.info("subscription confirmed user=%s first=%s", username, first_activation)
        if doc.get("backfill_status") == "pending" and self._queue is not None:
            try:
                self._queue.enqueue_backfill(username)
            except Exception:
                # The subscription stands; the weekly job also picks up pending backfills.
                log.exception("could not queue backfill user=%s", username)
        return doc

    # ------------------------------------------------------------ unsubscribe / delete

    def unsubscribe(self, username: str, token: str) -> None:
        username = self._username_or_invalid(username)
        doc = self._check_unsubscribe_token(username, token)
        if doc.get("status") != "unsubscribed":
            doc["status"] = "unsubscribed"
            doc["unsubscribed_at"] = self._clock()
            self._users.put(username, doc)
            log.info("unsubscribed user=%s", username)

    def delete_data(self, username: str, token: str) -> int:
        username = self._username_or_invalid(username)
        self._check_unsubscribe_token(username, token)
        deleted = self._gold.delete_user(username)
        self._users.delete(username)
        log.info("deleted user=%s gold_objects=%d", username, deleted)
        return deleted

    def unsubscribe_link(self, username: str, token: str) -> str:
        return self._settings.link("/api/unsubscribe", username, token)

    # ------------------------------------------------------------ internals

    @staticmethod
    def _username_or_invalid(username: str) -> str:
        try:
            return normalise_username(username)
        except ValueError as e:
            raise InvalidToken(username) from e

    def _check_unsubscribe_token(self, username: str, token: str) -> dict:
        doc = self._users.get(username)
        if not doc or not doc.get("unsubscribe_token") or not hmac.compare_digest(doc["unsubscribe_token"], token):
            raise InvalidToken(username)
        return doc

    def _confirm_email(self, username: str, email: str, token: str) -> Email:
        name = self._settings.app_name
        link = self._settings.link("/api/confirm", username, token)
        text = (
            f"Confirm your weekly {name} review for {username}.\n\n"
            f"Open this link and press Confirm:\n{link}\n\n"
            f"The link works for 48 hours. If you didn't ask for this, ignore this email "
            f"and nothing will be sent.\n\n"
            f"Unofficial. Not affiliated with Chess.com."
        )
        return Email(
            to=email,
            subject=f"Confirm your weekly {name} review",
            html=confirm_email_html(name, username, link),
            text=text,
        )


# ---------------------------------------------------------------- email HTML (Wrapped look)

BG, CARD, TEXT, MUTED, AMBER = "#101114", "#1A1C22", "#F3EFE6", "#9A9AA3", "#FFB547"


def confirm_email_html(app_name: str, username: str, link: str) -> str:
    n, u, l = html.escape(app_name), html.escape(username), html.escape(link, quote=True)
    return f"""<!DOCTYPE html>
<html><body style="margin:0;padding:0;background:{BG};">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="background:{BG};padding:32px 16px;">
<tr><td align="center">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="max-width:480px;background:{CARD};border-radius:16px;padding:32px;font-family:Inter,Arial,sans-serif;color:{TEXT};">
<tr><td style="font-size:13px;letter-spacing:.08em;text-transform:uppercase;color:{AMBER};font-weight:700;">{n}</td></tr>
<tr><td style="padding-top:12px;font-size:24px;font-weight:700;line-height:1.25;font-family:'Space Grotesk',Arial,sans-serif;">Confirm your weekly review for {u}</td></tr>
<tr><td style="padding-top:12px;font-size:15px;line-height:1.5;color:{MUTED};">Every Saturday: your games, results and rating moves from the week. Press the button to start.</td></tr>
<tr><td style="padding-top:24px;"><a href="{l}" style="display:inline-block;background:{AMBER};color:{BG};font-weight:700;font-size:15px;text-decoration:none;padding:12px 22px;border-radius:999px;">Confirm my email</a></td></tr>
<tr><td style="padding-top:24px;font-size:13px;line-height:1.5;color:{MUTED};">The link works for 48 hours. If you didn't ask for this, ignore this email and nothing will be sent.</td></tr>
<tr><td style="padding-top:24px;font-size:12px;color:{MUTED};">Unofficial &middot; not affiliated with Chess.com</td></tr>
</table></td></tr></table>
</body></html>"""
