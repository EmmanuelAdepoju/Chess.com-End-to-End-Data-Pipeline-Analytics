# api/: Wrapped API (FastAPI, Cloud Run)

```
GET  /api/health
POST /api/wrapped          {"username": "rhythmbear1", "tz": "Africa/Lagos", "year"?: 2025}
POST /api/video            {"username", "tz", "year"?}     -> 200 signed link | 202 rendering
POST /api/subscribe        {"username", "email", "tz"}       -> 202, confirmation email
GET  /api/confirm          ?u=&t=  page with a Confirm button  (link in the email)
POST /api/confirm          form u, t
GET  /api/unsubscribe      ?u=&t=  page with Unsubscribe / Delete my data
POST /api/unsubscribe      form, or RFC 8058 one-click
POST /api/delete-my-data   form u, t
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
| 429 | `rate_limited` | Too many requests, fresh builds, renders or sign-ups from one IP (`Retry-After` set) |
| 400 | `no_games` | Video: the year has no games, so there's nothing to render |
| 400 | `invalid_email` | Subscribe: bad address |
| 503 | `email_unavailable` | Subscribe: Resend refused or failed |
| 503 | `chesscom_unavailable` | Chess.com kept failing after retries (`Retry-After: 60`) |
| 502 | `chesscom_error` | Unexpected Chess.com response |
| 500 | `internal` | Payload failed the contract (logged, not cached) |

Errors are `{"error": {"code", "message"}}`; `message` is user-facing copy.

## Video (`app/video.py`)

`POST /api/video` takes the same body as `/api/wrapped` and gets the payload
the same way (cache, or a build). The page calls it, then polls the same call.

- **Ready:** `200 {"status": "ready", "url", "filename"}`. `url` is a V4 signed
  link, valid 1 hour, that downloads `chess-wrapped-<user>-<year>.mp4`
  (`Content-Disposition: attachment`). `cw-api` signs it through the IAM API (it
  holds Token Creator on itself), so there's no key file.
- **Rendering:** `202 {"status": "rendering", "expected_seconds": 60}`. The
  first call queues a Cloud Tasks render on the private `wrapped-render` service
  (`render/`); Firestore `renders/<user>_<year>` remembers it, so polling doesn't
  queue it again. After 15 minutes with no file, the next call queues it again.
- The MP4 is named by what it shows, `videos/<user>_<year>_<hash>.mp4` (hash of
  the payload minus `generated_at`), so a rebuilt Wrapped with new games gets
  a new video, and an unchanged one never renders twice.
- A new render costs from the per-IP render budget (3 an hour); a video that's
  already made doesn't.

Verified live (Dec 2026): first call 202, the render took 37 s on the service,
the link served a 1080×1920 h264 MP4 (1.2 MB) as an attachment, and the bucket's
CORS let the site's origin fetch it.

## Subscriptions (C3)

Double opt-in, in `app/subscriptions.py`; subscribers live in Firestore `users/<username>`.

1. `POST /api/subscribe` checks the Chess.com player exists, stores a *pending*
   subscription and emails a confirmation link (Resend). The reply is the same
   whether or not the username was already subscribed, and a confirmation for the
   same address isn't re-sent within 10 minutes.
2. The link opens a page with a **Confirm** button; only the POST activates.
   Mail scanners open links on their own, so GET never changes anything.
   Tokens are single use, valid 48 h, and only their SHA-256 is stored.
3. Confirming sets `status: active`, the email and timezone, `backfill_start`
   (`chess_pipeline.backfill`: 1 Jan this year, or last year when joining
   Jan–Mar) and `backfill_status: pending`. The backfill runs only after
   confirmation, so an unconfirmed address never causes Chess.com traffic.
   The worker that picks it up is checklist B4.
4. Every email will carry an unsubscribe link (`unsubscribe_token` on the doc):
   a page with **Unsubscribe** and **Unsubscribe and delete all my data**.
   One-click unsubscribe from mail clients (RFC 8058) posts to the same URL.
   Delete removes the user doc and their gold partitions in GCS.
5. A new email for an active subscriber only replaces the old one once confirmed.

Sender: `EMAIL_FROM`, set by Terraform (`email_from`). Live:
`Chess Wrapped <chesswrapped@mail.meetremi.me>`, a domain verified in Resend. The
default, Resend's test sender `onboarding@resend.dev`, only delivers to the Resend
account's own address, so it's for local and test setups only.

## Backfill worker (B4)

`app/worker.py`, deployed as the **private** Cloud Run service `wrapped-worker`
(same image, `ROLE=worker`, internal ingress, runs as `cw-weekly`).

1. Confirming a subscription queues a Cloud Task on the `backfill` queue
   (`infra/worker.tf`: one task at a time, 6 attempts, 1 min to 1 h backoff).
2. Cloud Tasks calls `POST /internal/backfill {"username"}` with an OIDC token
   for `cw-tasks`, the only account allowed to invoke the worker.
3. The worker fetches every archive month from `backfill_start`, writes one
   gold partition per month (`chess_pipeline.backfill.run_backfill`), and sets
   `backfill_status: done`, `games_stored` and the `watermark` (newest archive
   month, its ETag, newest game end time) for the weekly job.

Retries are safe: partitions are overwritten, a finished backfill is skipped,
unsubscribed or deleted users are skipped, and if "delete my data" lands while
a backfill is writing, the worker deletes what it wrote. Only field-level
updates touch the user doc, so a concurrent unsubscribe is never overwritten.
Verified live: 12 months, 2,191 games in 10 s.

## Weekly email (E1–E3)

`app/weekly.py` on the same worker: Cloud Scheduler (`weekly-report`,
`infra/worker.tf`) calls `POST /internal/weekly` every hour, Friday to Sunday
UTC, as `cw-tasks`. Each call goes through the active subscribers and handles
those who are due: Saturday 08:00 or later in their timezone, before Monday,
and this week not done yet.

1. History: the backfill runs inline if it never finished; otherwise
   `run_backfill(..., watermark=...)` fetches only the watermark month (with its
   ETag, so unchanged = 304) and newer months.
2. `chess_pipeline.weekly.build_weekly` for the 7 local days to Friday,
   validated against `weekly_report.schema.json` (fails closed).
3. No games: no email, `quiet_weeks + 1`; at 4, `paused_at` is set. A sent
   week resets both.
4. `app/weekly_email.py` renders it (HTML in the Wrapped look, plain text,
   `List-Unsubscribe` + one-click headers) and sends with the idempotency key
   `weekly/<user>/<friday>`; then `last_report_week` is recorded.

One subscriber's failure is logged and counted; the next hourly call retries
it. A call stops starting new subscribers after 600 s (worker timeout 900 s).
The response counts outcomes: `{"sent": 3, "quiet": 1, "not_due": 40}`.

Verified live (6 Dec 2026, Resend's `delivered@resend.dev` test inbox):
inline backfill of 12 months plus the report and send took 7.6 s; a rerun
did nothing; a forced resend refreshed with a 304 and Resend dropped the
duplicate.

## Abuse limits (C4)

- **Per IP, in each instance's memory** (`app/ratelimit.py`, token buckets):
  20 requests a minute, and 10 *fresh builds* an hour. Cache hits don't spend
  the build budget, so re-watching a Wrapped is never blocked by it.
- The client IP is the entry Cloud Run appends to `X-Forwarded-For`
  (`TRUSTED_PROXY_HOPS=1`); anything a client sends in that header itself is
  ignored. Verified live: 30 requests with 30 spoofed addresses were still limited.
- **Behind Firebase Hosting** (the site's calls), Hosting replaces the header
  with the visitor's address and Cloud Run appends Hosting's own, a different
  Google address almost every request: `<visitor>, <hosting>`. When the
  appended entry is in Hosting's ranges (`TRUSTED_PROXY_NETS`, Google's own
  front-end blocks, which Cloud customers can't rent), the entry to its left is
  the visitor. A direct caller can't get a Google address appended, so the
  spoofing guard still holds. Verified live (Dec 2026): a spoofed header sent
  through Hosting never reached the API.
- Each instance counts separately, so the real ceiling is limit x instances
  (max 3). Logs carry a hash of the IP, never the IP.
- Cloud Run caps: at most 3 instances x 4 concurrent requests, and Chess.com
  calls are serial per instance; the 24 h cache absorbs repeat lookups; the
  $10 budget alert backs it all up.

## Config (env)

| Var | Default | |
|---|---|---|
| `BACKEND` | `memory` | `firestore` on Cloud Run (Firestore cache + users, GCS gold) |
| `GOLD_BUCKET` | | Required with `firestore`: subscribers' stored games |
| `PUBLIC_BASE_URL` | `http://localhost:8000` | Base for links in emails; required with `firestore` |
| `RESEND_API_KEY` | | From Secret Manager on Cloud Run; unset = emails kept in memory |
| `EMAIL_FROM` | `Chess Wrapped <onboarding@resend.dev>` | |
| `APP_NAME` | `Chess Wrapped` | Name in emails and pages |
| `RATE_SUBSCRIBES_PER_HOUR` | `5` | Sign-ups per IP, per instance |
| `RATE_RENDERS_PER_HOUR` | `3` | New video renders per IP, per instance |
| `VIDEO_BUCKET` | | Where the MP4s are (the `wrapped` bucket); unset = in memory |
| `RENDER_QUEUE`, `RENDER_URL` | | Cloud Tasks render queue and the render service; unset = renders queued in memory |
| `TASKS_QUEUE` | | Cloud Tasks queue path; unset = backfills queued in memory |
| `WORKER_URL`, `TASKS_INVOKER_SA` | | Where tasks go, and the identity they're signed as |
| `ROLE` | `api` | `worker` serves `app.worker:app` instead (backfills and the weekly email; it needs the email vars too) |
| `GOOGLE_CLOUD_PROJECT` | from credentials | |
| `CACHE_TTL_HOURS` | `24` | |
| `CHESSCOM_CONTACT` | | Contact address in the Chess.com User-Agent |
| `RATE_REQUESTS_PER_MINUTE` | `20` | Per IP, per instance |
| `RATE_BUILDS_PER_HOUR` | `10` | Fresh builds per IP, per instance |
| `TRUSTED_PROXY_HOPS` | `1` | Proxies in front that append to `X-Forwarded-For` |
| `TRUSTED_PROXY_NETS` | `142.250.0.0/15,66.249.64.0/19` | Firebase Hosting's source ranges; from these, the visitor is one entry further left |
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
PYTHONPATH=../pipeline BACKEND=firestore GOLD_BUCKET=eternal-centaur-433623-m1-gold PUBLIC_BASE_URL=http://localhost:8000 \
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
