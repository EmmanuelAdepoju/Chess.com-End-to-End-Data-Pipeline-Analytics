"""Wrapped API (Cloud Run).

    GET  /api/health
    POST /api/wrapped          {"username", "tz"}           -> Wrapped payload (contract v1)
    POST /api/subscribe        {"username", "email", "tz"}  -> 202, confirmation email sent
    GET  /api/confirm          ?u=&t=  page with a Confirm button  (link in the email)
    POST /api/confirm          form u, t                     -> subscription active
    GET  /api/unsubscribe      ?u=&t=  page with Unsubscribe / Delete buttons
    POST /api/unsubscribe      form or one-click (RFC 8058)  -> unsubscribed
    POST /api/delete-my-data   form u, t                     -> subscriber and stored games deleted

JSON errors are {"error": {"code", "message"}} with copy the frontend can show as is.
"""

from __future__ import annotations

import hashlib
import logging
import os
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import timedelta
from urllib.parse import parse_qs

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import HTMLResponse, JSONResponse
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool

from chess_pipeline.extract import ChessComClient, ChessComError, ChessComUnavailable, PlayerNotFound
from chess_pipeline.openings import default_book

from . import pages
from .cache import FirestoreCache, MemoryCache
from .logging_setup import setup_logging
from .mailer import MailError, MemoryMailer, ResendMailer
from .ratelimit import RateLimited, RateLimiter, client_ip
from .subscriptions import EmailSettings, InvalidEmail, InvalidToken, SubscriptionService
from .users import FirestoreUserStore, GcsGoldStore, MemoryGoldStore, MemoryUserStore
from .wrapped import ContractViolation, InvalidTimezone, WrappedService

setup_logging()
log = logging.getLogger(__name__)


class WrappedRequest(BaseModel):
    username: str = Field(min_length=1, max_length=50)
    tz: str = Field(default="UTC", min_length=1, max_length=64)


class SubscribeRequest(WrappedRequest):
    email: str = Field(min_length=3, max_length=254)


@dataclass
class Limits:
    requests: RateLimiter    # every API call, per IP
    builds: RateLimiter      # fresh Wrapped builds (Chess.com traffic), per IP
    subscribes: RateLimiter  # confirmation emails, per IP
    trusted_hops: int = 1

    @classmethod
    def from_env(cls) -> "Limits":
        env = os.environ.get
        return cls(
            requests=RateLimiter(int(env("RATE_REQUESTS_PER_MINUTE", "20")), 60),
            builds=RateLimiter(int(env("RATE_BUILDS_PER_HOUR", "10")), 3600),
            subscribes=RateLimiter(int(env("RATE_SUBSCRIBES_PER_HOUR", "5")), 3600),
            trusted_hops=int(env("TRUSTED_PROXY_HOPS", "1")),
        )


def _short_hash(value: str) -> str:
    """Log a stable pseudonym for a client IP, not the IP itself."""
    return hashlib.sha256(value.encode()).hexdigest()[:10]


def _error(status: int, code: str, message: str, headers: dict | None = None) -> JSONResponse:
    return JSONResponse({"error": {"code": code, "message": message}}, status_code=status, headers=headers)


def _rate_limited(e: RateLimited, message: str) -> JSONResponse:
    return _error(429, "rate_limited", message, headers={"Retry-After": str(max(1, round(e.retry_after)))})


# ---------------------------------------------------------------- wiring from env

def _backend() -> str:
    """BACKEND=firestore on Cloud Run (Firestore + GCS); memory for local dev."""
    backend = os.environ.get("BACKEND") or os.environ.get("CACHE_BACKEND", "memory")
    if backend not in ("firestore", "memory"):
        raise ValueError(f"unknown BACKEND {backend!r}")
    return backend


_firestore_client = None


def _firestore():
    global _firestore_client
    if _firestore_client is None:
        from google.cloud import firestore

        _firestore_client = firestore.Client(project=os.environ.get("GOOGLE_CLOUD_PROJECT"))
    return _firestore_client


def service_from_env(client: ChessComClient) -> WrappedService:
    cache = FirestoreCache(_firestore()) if _backend() == "firestore" else MemoryCache()
    ttl = timedelta(hours=float(os.environ.get("CACHE_TTL_HOURS", "24")))
    return WrappedService(client, cache, ttl=ttl)


def subscriptions_from_env(client: ChessComClient) -> SubscriptionService:
    env = os.environ.get
    if _backend() == "firestore":
        from google.cloud import storage

        users = FirestoreUserStore(_firestore())
        gold = GcsGoldStore(storage.Client(project=env("GOOGLE_CLOUD_PROJECT")), os.environ["GOLD_BUCKET"])
        base_url = os.environ["PUBLIC_BASE_URL"]
    else:
        users, gold, base_url = MemoryUserStore(), MemoryGoldStore(), env("PUBLIC_BASE_URL", "http://localhost:8000")
    key = env("RESEND_API_KEY")
    mailer = ResendMailer(key, env("EMAIL_FROM", "Chess Wrapped <onboarding@resend.dev>")) if key else MemoryMailer()
    settings = EmailSettings(app_name=env("APP_NAME", "Chess Wrapped"), public_base_url=base_url)
    return SubscriptionService(client, users, gold, mailer, settings)


# ---------------------------------------------------------------- app

def create_app(
    service: WrappedService | None = None,
    limits: Limits | None = None,
    subscriptions: SubscriptionService | None = None,
) -> FastAPI:
    limits = limits or Limits.from_env()
    hops = limits.trusted_hops

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        # Pay the setup cost (clients, opening book, schema) at startup, not on
        # the first user's request, and fail fast on bad config.
        get_service()
        get_subscriptions()
        default_book()
        yield

    app = FastAPI(title="Chess Wrapped API", docs_url=None, redoc_url=None, lifespan=lifespan)
    app.state.service = service
    app.state.subscriptions = subscriptions
    app.state.chesscom = None

    # Built lazily so importing the app needs no credentials. One Chess.com
    # client per process, shared, so its serial lock covers every caller.
    def chesscom() -> ChessComClient:
        if app.state.chesscom is None:
            app.state.chesscom = ChessComClient()
        return app.state.chesscom

    def get_service() -> WrappedService:
        if app.state.service is None:
            app.state.service = service_from_env(chesscom())
        return app.state.service

    def get_subscriptions() -> SubscriptionService:
        if app.state.subscriptions is None:
            app.state.subscriptions = subscriptions_from_env(chesscom())
        return app.state.subscriptions

    @app.exception_handler(RequestValidationError)
    async def bad_body(request: Request, __: RequestValidationError) -> JSONResponse:
        if request.url.path == "/api/subscribe":
            return _error(400, "bad_request", "Send a Chess.com username, an email address and a timezone.")
        return _error(400, "bad_request", "Send a Chess.com username and a timezone.")

    @app.exception_handler(Exception)
    async def unexpected(request: Request, exc: Exception) -> JSONResponse:
        log.error("unhandled error on %s %s", request.method, request.url.path, exc_info=exc)
        return _error(500, "internal", "Something went wrong on our side. Try again in a moment.")

    @app.get("/api/health")
    def health() -> dict:
        return {"status": "ok"}

    def chesscom_error(e: Exception, username: str) -> JSONResponse | None:
        """Shared mapping for errors both JSON endpoints can raise."""
        if isinstance(e, InvalidTimezone):
            return _error(400, "invalid_timezone", "We couldn't read your timezone. Refresh the page and try again.")
        if isinstance(e, PlayerNotFound):
            return _error(404, "user_not_found", "We couldn't find that Chess.com username. Check the spelling?")
        if isinstance(e, ValueError):  # normalise_username
            return _error(400, "invalid_username", "That doesn't look like a Chess.com username.")
        if isinstance(e, ChessComUnavailable):
            log.warning("chess.com unavailable for %s", username)
            return _error(503, "chesscom_unavailable",
                          "Chess.com isn't answering right now. Give it a minute and try again.",
                          headers={"Retry-After": "60"})
        if isinstance(e, ChessComError):
            log.exception("unexpected chess.com response for %s", username)
            return _error(502, "chesscom_error", "Chess.com sent something we didn't expect. Try again shortly.")
        return None

    # Sync handlers: FastAPI runs them in worker threads, and the Chess.com
    # client serialises its own calls.
    @app.post("/api/wrapped")
    def wrapped(body: WrappedRequest, request: Request):
        ip = client_ip(request, hops)
        try:
            limits.requests.take(ip)
            result = get_service().get(body.username, body.tz, before_build=lambda: limits.builds.take(ip))
        except RateLimited as e:
            log.warning("rate limited client=%s", _short_hash(ip))
            return _rate_limited(e, "You're making Wrappeds faster than we can fetch them. Try again in a few minutes.")
        except ContractViolation:
            return _error(500, "internal", "Something went wrong building your Wrapped. We've logged it.")
        except (ValueError, ChessComError) as e:
            return chesscom_error(e, body.username)
        return JSONResponse(result.payload, headers={"X-Wrapped-Cache": "hit" if result.cache_hit else "miss"})

    @app.post("/api/subscribe", status_code=202)
    def subscribe(body: SubscribeRequest, request: Request):
        ip = client_ip(request, hops)
        try:
            limits.requests.take(ip)
            limits.subscribes.take(ip)
            get_subscriptions().subscribe(body.username, body.email, body.tz)
        except RateLimited as e:
            log.warning("subscribe rate limited client=%s", _short_hash(ip))
            return _rate_limited(e, "Too many sign-ups from here. Try again later.")
        except InvalidEmail:
            return _error(400, "invalid_email", "That email address doesn't look right.")
        except MailError:
            log.exception("confirmation email failed")
            return _error(503, "email_unavailable", "We couldn't send the confirmation email. Try again shortly.")
        except (ValueError, ChessComError) as e:
            return chesscom_error(e, body.username)
        # Same reply whether or not the username was already subscribed.
        return JSONResponse(
            {"status": "check_inbox", "message": "Check your inbox for a link to confirm."}, status_code=202
        )

    # ---------------------------------------------------------------- email links (HTML)

    async def link_params(request: Request) -> tuple[str, str]:
        """u and t from the form body, falling back to the query string (one-click unsubscribe)."""
        form = parse_qs((await request.body()).decode(errors="replace")) if request.method == "POST" else {}
        get = lambda k: (form.get(k) or [request.query_params.get(k, "")])[0]  # noqa: E731
        return get("u")[:50], get("t")[:100]

    async def guarded(request: Request, action, done) -> HTMLResponse:
        try:
            limits.requests.take(client_ip(request, hops))
        except RateLimited:
            return HTMLResponse(pages.invalid_link(), status_code=429)
        u, t = await link_params(request)
        try:
            await run_in_threadpool(action, u, t)
        except InvalidToken:
            return HTMLResponse(pages.invalid_link(), status_code=400)
        return HTMLResponse(done(u.strip().lower()))

    @app.get("/api/confirm", response_class=HTMLResponse)
    async def confirm_page(request: Request):
        u, t = await link_params(request)
        return pages.confirm_form(u, t)

    @app.post("/api/confirm", response_class=HTMLResponse)
    async def confirm(request: Request):
        return await guarded(request, get_subscriptions().confirm, pages.confirmed)

    @app.get("/api/unsubscribe", response_class=HTMLResponse)
    async def manage_page(request: Request):
        u, t = await link_params(request)
        return pages.manage_form(u, t)

    @app.post("/api/unsubscribe", response_class=HTMLResponse)
    async def unsubscribe(request: Request):
        return await guarded(request, get_subscriptions().unsubscribe, pages.unsubscribed)

    @app.post("/api/delete-my-data", response_class=HTMLResponse)
    async def delete_my_data(request: Request):
        return await guarded(request, get_subscriptions().delete_data, lambda _u: pages.deleted())

    return app


app = create_app()
