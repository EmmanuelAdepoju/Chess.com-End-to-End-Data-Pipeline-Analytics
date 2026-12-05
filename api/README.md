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

## Latency (C2)

`bench_wrapped.py` times each stage of a build against live Chess.com.
Year 2026, run on 5 Dec 2026 on an 8-core laptop (i7-8850H), each account cold then warm:

| Account | Archive calls | Games in year | Fetch | Transform | Stats | Total | Peak memory |
|---|---|---|---|---|---|---|---|
| hikaru | 13 | 5,771 | 11.6 / 12.7 s | 2.9 / 2.6 s | 0.7 / 1.0 s | **15.3 / 16.3 s** | 266 MB |
| penguingm1 | 12 | 2,222 | 10.6 / 5.7 s | 2.4 / 1.7 s | 0.8 / 0.7 s | 13.8 / 8.1 s | 212 MB |
| rhythmbear1 | 13 | 2,189 | 6.4 / 6.0 s | 4.9 / 5.4 s | 1.8 / 1.5 s | 13.0 / 13.0 s | 204 MB |
| magnuscarlsen | 13 | 1,388 | 6.9 / 4.2 s | 1.1 / 2.8 s | 1.0 / 1.7 s | 9.0 / 8.8 s | 197 MB |
| danielnaroditsky | 0 | 0 | 0.6 / 0.4 s | | | 0.8 / 0.5 s | 134 MB |

- Fetching from Chess.com is 50–80% of the time and varies run to run (one
  earlier cold build of rhythmbear1 took 28.8 s end to end).
- Validation against the contract costs ~0.02 s.
- Peak memory stays under 300 MB, so 512 MiB per instance is enough; 1 GiB gives headroom.
- Transform and stats are CPU work that will be slower on a 1 vCPU Cloud Run
  instance than on this laptop. Re-measure on Cloud Run after deploy (C5).

```bash
PYTHONPATH=../pipeline python bench_wrapped.py --year 2026 rhythmbear1 hikaru
```
