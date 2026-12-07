"""Background worker (private Cloud Run service `wrapped-worker`, same image, ROLE=worker).

    POST /internal/backfill  {"username": "..."}   Cloud Tasks, when a subscription is confirmed
    POST /internal/weekly                          Cloud Scheduler, hourly Fri-Sun UTC (app.weekly)

Cloud Run only admits requests carrying an OIDC token for the cw-tasks service
account (infra/worker.tf), so there's no auth code here. A 5xx makes Cloud
Tasks retry with backoff; a 200 ends the task, including "nothing to do".

The service runs one instance handling one request at a time, so backfills and
the weekly run never call Chess.com at the same time.
"""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from datetime import date, datetime, timezone
from typing import Callable

from fastapi import FastAPI
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from chess_pipeline.backfill import run_backfill
from chess_pipeline.extract import ChessComClient, PlayerNotFound, normalise_username
from chess_pipeline.openings import default_book

from . import wiring
from .logging_setup import setup_logging
from .users import GoldStore, UserStore
from .weekly import WeeklyRunner

setup_logging()
log = logging.getLogger(__name__)


class BackfillRequest(BaseModel):
    username: str = Field(min_length=1, max_length=50)


class BackfillRunner:
    def __init__(
        self,
        client: ChessComClient,
        users: UserStore,
        gold: GoldStore,
        root: str,
        *,
        clock: Callable[[], datetime] = lambda: datetime.now(timezone.utc),
    ) -> None:
        self._client = client
        self._users = users
        self._gold = gold
        self._root = root
        self._clock = clock

    def run(self, username: str) -> str:
        """Load a confirmed subscriber's history into gold. Returns what happened."""
        u = normalise_username(username)
        doc = self._users.get(u)
        if not doc or doc.get("status") != "active":
            return "skipped"  # unsubscribed or deleted since it was queued
        if doc.get("backfill_status") == "done":
            return "already_done"  # a retried or duplicate task

        # Field-level updates only: never overwrite an unsubscribe that lands meanwhile.
        self._users.update(u, {"backfill_status": "running", "backfill_started_at": self._clock()})
        try:
            result = run_backfill(
                self._client, u, doc["timezone"], date.fromisoformat(doc["backfill_start"]), self._root
            )
        except PlayerNotFound:
            self._users.update(u, {"backfill_status": "failed", "backfill_error": "player_not_found"})
            return "player_not_found"  # retrying won't help
        except Exception as e:
            self._users.update(u, {"backfill_status": "failed", "backfill_error": type(e).__name__})
            raise  # 500 -> Cloud Tasks retries

        done = self._users.update(u, {
            "backfill_status": "done",
            "backfill_completed_at": self._clock(),
            "backfill_error": None,
            "games_stored": result.games,
            "watermark": result.watermark(),
        })
        if not done:
            # "Delete my data" ran while we were writing: remove what we just stored.
            self._gold.delete_user(u)
            return "deleted_meanwhile"
        log.info("backfill done user=%s months=%d games=%d", u, len(result.months), result.games)
        return "done"


def runners_from_env() -> tuple[BackfillRunner, WeeklyRunner]:
    client, users, gold, root = ChessComClient(), wiring.user_store(), wiring.gold_store(), wiring.storage_root()
    backfill = BackfillRunner(client, users, gold, root)
    weekly = WeeklyRunner(
        client, users, gold, wiring.mailer(), wiring.email_settings(), root, backfill=backfill.run
    )
    return backfill, weekly


def create_worker_app(runner: BackfillRunner | None = None, weekly: WeeklyRunner | None = None) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        get_runner()
        default_book()
        yield

    app = FastAPI(title="Chess Wrapped worker", docs_url=None, redoc_url=None, lifespan=lifespan)
    app.state.runner, app.state.weekly = runner, weekly

    def get_runner() -> BackfillRunner:
        if app.state.runner is None:
            app.state.runner, app.state.weekly = runners_from_env()
        return app.state.runner

    def get_weekly() -> WeeklyRunner:
        get_runner()
        return app.state.weekly

    @app.get("/api/health")
    def health() -> dict:
        return {"status": "ok"}

    @app.post("/internal/backfill")
    def backfill(body: BackfillRequest):
        try:
            outcome = get_runner().run(body.username)
        except ValueError:
            return JSONResponse({"result": "invalid_username"})  # don't retry garbage
        except Exception:
            log.exception("backfill failed user=%s", body.username)
            return JSONResponse({"result": "error"}, status_code=500)
        return {"result": outcome}

    @app.post("/internal/weekly")
    def weekly_run():
        # Per-subscriber failures are counted, not raised: a rerun is the next hourly call.
        return {"result": get_weekly().sweep()}

    return app


app = create_worker_app()
