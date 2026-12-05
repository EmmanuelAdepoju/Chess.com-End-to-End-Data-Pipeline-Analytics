"""Wrapped API (Cloud Run).

    POST /api/wrapped  {"username": "...", "tz": "Africa/Lagos"}  -> Wrapped payload (contract v1)
    GET  /api/health

Errors are {"error": {"code", "message"}} with copy the frontend can show as is.
"""

from __future__ import annotations

import logging
import os
from datetime import timedelta

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from chess_pipeline.extract import ChessComClient, ChessComError, ChessComUnavailable, PlayerNotFound

from .cache import FirestoreGcsCache, MemoryCache
from .wrapped import ContractViolation, InvalidTimezone, WrappedService

log = logging.getLogger(__name__)
logging.basicConfig(level=os.environ.get("LOG_LEVEL", "INFO"), format="%(levelname)s %(name)s: %(message)s")


class WrappedRequest(BaseModel):
    username: str = Field(min_length=1, max_length=50)
    tz: str = Field(default="UTC", min_length=1, max_length=64)


def _error(status: int, code: str, message: str, headers: dict | None = None) -> JSONResponse:
    return JSONResponse({"error": {"code": code, "message": message}}, status_code=status, headers=headers)


def service_from_env() -> WrappedService:
    """CACHE_BACKEND=firestore (Cloud Run) needs WRAPPED_BUCKET; memory is for local dev."""
    backend = os.environ.get("CACHE_BACKEND", "memory")
    if backend == "firestore":
        from google.cloud import firestore, storage

        project = os.environ.get("GOOGLE_CLOUD_PROJECT")
        cache = FirestoreGcsCache(
            firestore.Client(project=project),
            storage.Client(project=project),
            os.environ["WRAPPED_BUCKET"],
        )
    elif backend == "memory":
        cache = MemoryCache()
    else:
        raise ValueError(f"unknown CACHE_BACKEND {backend!r}")
    ttl = timedelta(hours=float(os.environ.get("CACHE_TTL_HOURS", "24")))
    return WrappedService(ChessComClient(), cache, ttl=ttl)


def create_app(service: WrappedService | None = None) -> FastAPI:
    app = FastAPI(title="Chess Wrapped API", docs_url=None, redoc_url=None)
    app.state.service = service

    def get_service() -> WrappedService:
        if app.state.service is None:  # built lazily so importing the app needs no credentials
            app.state.service = service_from_env()
        return app.state.service

    @app.exception_handler(RequestValidationError)
    async def bad_body(_: Request, __: RequestValidationError) -> JSONResponse:
        return _error(400, "bad_request", "Send a Chess.com username and a timezone.")

    @app.get("/api/health")
    def health() -> dict:
        return {"status": "ok"}

    # Sync handler: FastAPI runs it in a worker thread, and the Chess.com client
    # serialises its own calls.
    @app.post("/api/wrapped")
    def wrapped(body: WrappedRequest):
        try:
            result = get_service().get(body.username, body.tz)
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
