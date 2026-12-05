"""Wrapped API (Cloud Run).

    POST /api/wrapped  {"username": "...", "tz": "Africa/Lagos"}  -> Wrapped payload (contract v1)
    GET  /api/health

Errors are {"error": {"code", "message"}} with copy the frontend can show as is.
"""

from __future__ import annotations

import hashlib
import logging
import os
from contextlib import asynccontextmanager
from datetime import timedelta

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from chess_pipeline.extract import ChessComClient, ChessComError, ChessComUnavailable, PlayerNotFound
from chess_pipeline.openings import default_book

from .cache import FirestoreCache, MemoryCache
from .logging_setup import setup_logging
from .ratelimit import RateLimited, RateLimiter, client_ip
from .wrapped import ContractViolation, InvalidTimezone, WrappedService

setup_logging()
log = logging.getLogger(__name__)


class WrappedRequest(BaseModel):
    username: str = Field(min_length=1, max_length=50)
    tz: str = Field(default="UTC", min_length=1, max_length=64)


def _short_hash(value: str) -> str:
    """Log a stable pseudonym for a client IP, not the IP itself."""
    return hashlib.sha256(value.encode()).hexdigest()[:10]


def _error(status: int, code: str, message: str, headers: dict | None = None) -> JSONResponse:
    return JSONResponse({"error": {"code": code, "message": message}}, status_code=status, headers=headers)


def service_from_env() -> WrappedService:
    """CACHE_BACKEND=firestore on Cloud Run; memory is for local dev."""
    backend = os.environ.get("CACHE_BACKEND", "memory")
    if backend == "firestore":
        from google.cloud import firestore

        cache = FirestoreCache(firestore.Client(project=os.environ.get("GOOGLE_CLOUD_PROJECT")))
    elif backend == "memory":
        cache = MemoryCache()
    else:
        raise ValueError(f"unknown CACHE_BACKEND {backend!r}")
    ttl = timedelta(hours=float(os.environ.get("CACHE_TTL_HOURS", "24")))
    return WrappedService(ChessComClient(), cache, ttl=ttl)


def limiters_from_env() -> tuple[RateLimiter, RateLimiter, int]:
    """(all requests per IP, fresh builds per IP, trusted proxy hops)."""
    requests = RateLimiter(int(os.environ.get("RATE_REQUESTS_PER_MINUTE", "20")), 60)
    builds = RateLimiter(int(os.environ.get("RATE_BUILDS_PER_HOUR", "10")), 3600)
    return requests, builds, int(os.environ.get("TRUSTED_PROXY_HOPS", "1"))


def create_app(
    service: WrappedService | None = None,
    limits: tuple[RateLimiter, RateLimiter, int] | None = None,
) -> FastAPI:
    request_limit, build_limit, hops = limits or limiters_from_env()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        # Pay the setup cost (clients, opening book, schema) at startup, not on
        # the first user's request, and fail fast on bad config.
        get_service()
        default_book()
        yield

    app = FastAPI(title="Chess Wrapped API", docs_url=None, redoc_url=None, lifespan=lifespan)
    app.state.service = service

    def get_service() -> WrappedService:
        if app.state.service is None:  # built lazily so importing the app needs no credentials
            app.state.service = service_from_env()
        return app.state.service

    @app.exception_handler(RequestValidationError)
    async def bad_body(_: Request, __: RequestValidationError) -> JSONResponse:
        return _error(400, "bad_request", "Send a Chess.com username and a timezone.")

    @app.exception_handler(Exception)
    async def unexpected(request: Request, exc: Exception) -> JSONResponse:
        log.error("unhandled error on %s %s", request.method, request.url.path, exc_info=exc)
        return _error(500, "internal", "Something went wrong on our side. Try again in a moment.")

    @app.get("/api/health")
    def health() -> dict:
        return {"status": "ok"}

    # Sync handler: FastAPI runs it in a worker thread, and the Chess.com client
    # serialises its own calls.
    @app.post("/api/wrapped")
    def wrapped(body: WrappedRequest, request: Request):
        ip = client_ip(request, hops)
        try:
            request_limit.take(ip)
            result = get_service().get(body.username, body.tz, before_build=lambda: build_limit.take(ip))
        except RateLimited as e:
            log.warning("rate limited client=%s", _short_hash(ip))
            return _error(
                429, "rate_limited",
                "You're making Wrappeds faster than we can fetch them. Try again in a few minutes.",
                headers={"Retry-After": str(max(1, round(e.retry_after)))},
            )
        except InvalidTimezone:
            return _error(400, "invalid_timezone", "We couldn't read your timezone. Refresh the page and try again.")
        except PlayerNotFound:
            return _error(404, "user_not_found", "We couldn't find that Chess.com username. Check the spelling?")
        except ValueError:  # normalise_username
            return _error(400, "invalid_username", "That doesn't look like a Chess.com username.")
        except ChessComUnavailable:
            log.warning("chess.com unavailable for %s", body.username)
            return _error(
                503, "chesscom_unavailable",
                "Chess.com isn't answering right now. Give it a minute and try again.",
                headers={"Retry-After": "60"},
            )
        except ChessComError:
            log.exception("unexpected chess.com response for %s", body.username)
            return _error(502, "chesscom_error", "Chess.com sent something we didn't expect. Try again shortly.")
        except ContractViolation:
            return _error(500, "internal", "Something went wrong building your Wrapped. We've logged it.")
        return JSONResponse(result.payload, headers={"X-Wrapped-Cache": "hit" if result.cache_hit else "miss"})

    return app


app = create_app()
