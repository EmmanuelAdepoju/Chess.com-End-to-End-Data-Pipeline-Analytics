"""Sending email: Resend in production, an in-memory outbox for dev and tests."""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Protocol

import httpx

log = logging.getLogger(__name__)

RESEND_URL = "https://api.resend.com/emails"


class MailError(RuntimeError):
    """The provider refused or failed to take the email."""


@dataclass(frozen=True)
class Email:
    to: str
    subject: str
    html: str
    text: str
    headers: dict = field(default_factory=dict)
    # Resend drops a repeat with the same key for 24 h: a retried weekly run can't send twice.
    idempotency_key: str | None = None


class Mailer(Protocol):
    def send(self, email: Email) -> str: ...  # provider message id; raises MailError


class ResendMailer:
    def __init__(self, api_key: str, sender: str, *, transport: httpx.BaseTransport | None = None) -> None:
        self._sender = sender
        self._http = httpx.Client(
            transport=transport,
            timeout=15.0,
            headers={"Authorization": f"Bearer {api_key}"},
        )

    def send(self, email: Email) -> str:
        body = {
            "from": self._sender,
            "to": [email.to],
            "subject": email.subject,
            "html": email.html,
            "text": email.text,
        }
        if email.headers:
            body["headers"] = email.headers
        try:
            extra = {"Idempotency-Key": email.idempotency_key} if email.idempotency_key else None
            resp = self._http.post(RESEND_URL, json=body, headers=extra)
        except httpx.HTTPError as e:
            raise MailError(f"resend unreachable: {type(e).__name__}") from e
        if resp.status_code >= 300:
            # The body names the problem (e.g. unverified domain); never contains the key.
            raise MailError(f"resend HTTP {resp.status_code}: {resp.text[:300]}")
        return resp.json().get("id", "")


class MemoryMailer:
    """Keeps sent emails in a list. Used when no Resend key is configured."""

    def __init__(self) -> None:
        self.outbox: list[Email] = []

    def send(self, email: Email) -> str:
        self.outbox.append(email)
        log.info("email (not sent, memory mailer) to=%s subject=%r", "***", email.subject)
        return f"mem-{len(self.outbox)}"
