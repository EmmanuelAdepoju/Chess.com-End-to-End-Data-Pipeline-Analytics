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
| 429 | `rate_limited` | Too many requests or fresh builds from one IP (`Retry-After` set) |
| 503 | `chesscom_unavailable` | Chess.com kept failing after retries (`Retry-After: 60`) |
| 502 | `chesscom_error` | Unexpected Chess.com response |
| 500 | `internal` | Payload failed the contract (logged, not cached) |

Errors are `{"error": {"code", "message"}}`; `message` is user-facing copy.

## Abuse limits (C4)

- **Per IP, in each instance's memory** (`app/ratelimit.py`, token buckets):
  20 requests a minute, and 10 *fresh builds* an hour. Cache hits don't spend
  the build budget, so re-watching a Wrapped is never blocked by it.
- The client IP is the entry Cloud Run appends to `X-Forwarded-For`
  (`TRUSTED_PROXY_HOPS=1`); anything a client sends in that header itself is
  ignored. Verified live: 30 requests with 30 spoofed addresses were still limited.
  **When Firebase Hosting fronts the API (D7), re-check the header and set the
  hop count to match.**
- Each instance counts separately, so the real ceiling is limit x instances
  (max 3). Logs carry a hash of the IP, never the IP.
- Cloud Run caps: at most 3 instances x 4 concurrent requests, and Chess.com
  calls are serial per instance; the 24 h cache absorbs repeat lookups; the
  $10 budget alert backs it all up.

## Config (env)

| Var | Default | |
|---|---|---|
| `CACHE_BACKEND` | `memory` | `firestore` on Cloud Run |
| `GOOGLE_CLOUD_PROJECT` | from credentials | |
| `CACHE_TTL_HOURS` | `24` | |
| `CHESSCOM_CONTACT` | | Contact address in the Chess.com User-Agent |
| `RATE_REQUESTS_PER_MINUTE` | `20` | Per IP, per instance |
| `RATE_BUILDS_PER_HOUR` | `10` | Fresh builds per IP, per instance |
| `TRUSTED_PROXY_HOPS` | `1` | Proxies in front that append to `X-Forwarded-For` |
| `LOG_LEVEL` | `INFO` | |

## Deploy

- `api/Dockerfile` (build from the repo root). Logs are JSON lines that Cloud
  Logging parses; ERROR lines go to Error Reporting.
- Cloud Run service `wrapped-api` is defined in `infra/api.tf`: 1 vCPU, 1 GiB,
  concurrency 4, 0–3 instances, 120 s timeout, public, runs as `cw-api`.
- Pushes to `main` that touch the API deploy it (`.github/workflows/deploy-api.yml`):
  tests, build, push to Artifact Registry, `gcloud run deploy`, health check.
  Auth is keyless (Workload Identity Federation, `cw-deployer`).
- URL: `https://wrapped-api-4pwkd3nyfa-uc.a.run.app` (the site will reach it
  through the Firebase Hosting `/api/**` rewrite).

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

**On Cloud Run** (1 vCPU, 1 GiB, `us-central1`; same day, first request per account):

| Account | Games in year | Fetch | Total build | Request (miss) | Request (hit) |
|---|---|---|---|---|---|
| hikaru | 5,771 | 6.3 s | 12.9 s | **13.9 s** | 0.73 s |
| penguingm1 | 2,222 | 4.3 s | 7.4 s | 7.7 s | 0.61 s |
| magnuscarlsen | 1,388 | 1.8 s | 4.5 s | 4.9 s | 0.60 s |
| rhythmbear1 | 2,189 | 2.2 s | 4.9 s | 5.6 s | 0.61 s |

Fetching is 2–3x faster from `us-central1` than from Lagos. **Decision: keep
`/api/wrapped` synchronous** (worst case ~14 s against a 25 s bar and a 120 s
timeout); revisit only if production logs (`built wrapped ... total_s=`) show
otherwise.

```bash
PYTHONPATH=../pipeline python bench_wrapped.py --year 2026 rhythmbear1 hikaru
```
