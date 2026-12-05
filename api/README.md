# api/: Wrapped API (FastAPI, Cloud Run)

```
POST /api/wrapped  {"username": "rhythmbear1", "tz": "Africa/Lagos"}
GET  /api/health
```

`POST /api/wrapped` returns the Wrapped payload (contract v1,
`pipeline/contracts/wrapped_stats.schema.json`) for the year being wrapped:
last year through 31 January in the user's timezone, then the current year.

1. Normalise the username and validate the timezone.
2. Return the cached payload if it's under 24 h old and was built for the same
   timezone and contract version. Header `X-Wrapped-Cache: hit`.
3. Otherwise fetch the year from Chess.com, transform in memory, build the
   payload, validate it against the contract (fail closed), then cache it in
   Firestore `wrapped_cache/<user>_<year>` (payload as a JSON string, ~10 KB;
   not indexed; a TTL policy deletes the doc 30 days after it's written).

Concurrent requests for the same user wait for one build. A cache outage
never fails a request; it just means a rebuild.

| Status | `error.code` | When |
|---|---|---|
| 400 | `bad_request`, `invalid_username`, `invalid_timezone` | Bad input |
| 404 | `user_not_found` | Chess.com has no such player |
| 503 | `chesscom_unavailable` | Chess.com kept failing after retries (`Retry-After: 60`) |
| 502 | `chesscom_error` | Unexpected Chess.com response |
| 500 | `internal` | Payload failed the contract (logged, not cached) |

Errors are `{"error": {"code", "message"}}`; `message` is user-facing copy.

## Config (env)

| Var | Default | |
|---|---|---|
| `CACHE_BACKEND` | `memory` | `firestore` on Cloud Run |
| `GOOGLE_CLOUD_PROJECT` | from credentials | |
| `CACHE_TTL_HOURS` | `24` | |
| `CHESSCOM_CONTACT` | | Contact address in the Chess.com User-Agent |
| `LOG_LEVEL` | `INFO` | |

## Run

```bash
pip install -r requirements.txt
python -m pytest -q tests

# local, in-memory cache
PYTHONPATH=../pipeline uvicorn app.main:app --reload

# local against the real Firestore (your gcloud credentials)
PYTHONPATH=../pipeline CACHE_BACKEND=firestore \
  GOOGLE_CLOUD_PROJECT=eternal-centaur-433623-m1 GOOGLE_CLOUD_QUOTA_PROJECT=eternal-centaur-433623-m1 \
  uvicorn app.main:app
```
