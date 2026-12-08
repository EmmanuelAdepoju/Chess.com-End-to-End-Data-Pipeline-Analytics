# Chess Wrapped

**Your year in chess, wrapped.** Type any Chess.com username and get a story of
that player's year: games, rating, openings, best streaks and a chess persona.
Watch it as slides in the browser, download it as a 9:16 video for your stories,
and sign up for a weekly review by email.

**Live: [chess-wrapped.web.app](https://chess-wrapped.web.app)** · Built by
[Emmanuel Adepoju](https://www.linkedin.com/in/adepojuemmanuel/) · Not affiliated with Chess.com

<p>
  <img src="docs/architecture/img/site-landing.jpg" width="200" alt="Landing page: type a Chess.com username">
  <img src="docs/architecture/img/site-loading.jpg" width="200" alt="Loading screen while the year is fetched">
  <img src="docs/architecture/img/site-result.jpg" width="200" alt="The Wrapped playing in the browser">
</p>
<p>
  <img src="docs/architecture/img/video-intro.jpg" width="150" alt="Video slide: the year in numbers">
  <img src="docs/architecture/img/video-rating.jpg" width="150" alt="Video slide: rating over the year">
  <img src="docs/architecture/img/video-openings.jpg" width="150" alt="Video slide: favourite openings">
  <img src="docs/architecture/img/video-persona.jpg" width="150" alt="Video slide: chess persona">
</p>

This repo began as a batch ETL pipeline (Airflow, Azure, Postgres, Power BI) that
analysed one player's games. It has been rebuilt as a serverless product on
Google Cloud that works for anyone, on demand, and costs about nothing when idle.
The original is archived in [`airflow/`](airflow/README.md).

---

## Contents

1. [What it does](#what-it-does)
2. [Architecture](#architecture)
3. [Follow one request](#follow-one-request)
4. [From v1 to v2](#from-v1-to-v2)
5. [Engineering decisions](#engineering-decisions)
6. [Tech stack](#tech-stack)
7. [Repository layout](#repository-layout)
8. [Run it locally](#run-it-locally)
9. [Deploying](#deploying)
10. [Cost](#cost)
11. [Further reading](#further-reading)

## What it does

- **The Wrapped.** A short, animated story of the player's year, played in the
  browser with `@remotion/player`. Slides with too little data are skipped, never
  shown empty. Times are shown in the player's own timezone.
- **The video.** One click renders the same story as an MP4 (1080×1920) on a
  private render service. On phones it opens the share sheet, so it can go
  straight to a story or a chat; on desktop it downloads.
- **The weekly review.** Subscribers (double opt-in) get a Saturday email with
  their week: results, each time control, best and worst opening, longest win
  streak, busiest day and one insight. Every email has one-click unsubscribe and "delete my data".
- **Shareable links.** `chess-wrapped.web.app/?u=<username>` opens anyone's Wrapped.

## Architecture

```mermaid
flowchart LR
    user(["Browser"])
    hosting["Firebase Hosting<br/>static site + CDN"]
    api["wrapped-api<br/>Cloud Run, public<br/>FastAPI + DuckDB pipeline"]
    chess[("Chess.com<br/>public API")]
    fs[("Firestore<br/>cache, subscribers,<br/>render records")]
    gcs[("Cloud Storage<br/>Parquet games, MP4s")]
    tasks{{"Cloud Tasks"}}
    sched{{"Cloud Scheduler"}}
    worker["wrapped-worker<br/>Cloud Run, private<br/>backfills, weekly email"]
    render["wrapped-render<br/>Cloud Run, private<br/>Node + Remotion"]
    resend(["Resend<br/>email"])

    user -->|"site + /api/**"| hosting
    hosting -->|"/api/** rewrite"| api
    api -->|"one request at a time"| chess
    api <--> fs
    api -->|"backfill, render jobs"| tasks
    tasks -->|"OIDC"| worker
    tasks -->|"OIDC"| render
    sched -->|"hourly, Fri to Sun"| worker
    worker --> chess
    worker --> gcs
    worker --> resend
    render -->|"MP4"| gcs
    api -->|"confirmation email"| resend
    user -.->|"signed URL download"| gcs
```

The core idea: **the API answers quickly, and anything slow goes to a queue**
and is done by a private service. Everything scales to zero.

| Part | What it is | Its job | Code |
|---|---|---|---|
| Site | React 19 + TypeScript, built with Vite | Screens; plays the Wrapped; asks for the video and polls until it's ready | [`web/`](web/) |
| Firebase Hosting | Static host with a CDN | Serves the site and forwards `/api/**` to Cloud Run, so the browser talks to one origin (no CORS) | [`firebase.json`](firebase.json) |
| `wrapped-api` | FastAPI on Cloud Run, public | Builds the Wrapped, handles sign-ups and video requests, rate limits per IP | [`api/`](api/) |
| The pipeline | A Python library the API imports | Raw Chess.com JSON → star schema (DuckDB) → Wrapped payload and weekly report | [`pipeline/`](pipeline/) |
| Firestore | Serverless document database | 30-day Wrapped cache, subscribers, render records | [`infra/main.tf`](infra/main.tf) |
| Cloud Storage | Buckets | Subscribers' games as Parquet; the MP4s (deleted after 30 days) | [`infra/main.tf`](infra/main.tf) |
| Cloud Tasks | Managed queue with retries | Hands backfills to the worker and renders to the render service | [`api/app/tasks.py`](api/app/tasks.py) |
| `wrapped-worker` | Same image as the API with `ROLE=worker`, private | Loads a new subscriber's history; sends the Saturday email | [`api/app/worker.py`](api/app/worker.py) |
| `wrapped-render` | Node + Remotion on Cloud Run, private, 4 vCPU | Turns a payload into an MP4 (about 40 s) | [`render/`](render/) |
| Cloud Scheduler | Managed cron | Wakes the worker hourly at weekends, so every timezone gets Saturday morning | [`infra/worker.tf`](infra/worker.tf) |
| Resend | Email delivery | Confirmation and weekly emails | [`api/app/mailer.py`](api/app/mailer.py) |
| Infra | Terraform | Every cloud resource above, plus IAM, budget and deploy identity | [`infra/`](infra/) |

## Follow one request

Someone types `rhythmbear1` and presses the button:

1. The page sends `POST /api/wrapped {"username": "rhythmbear1", "tz": "Africa/Lagos"}`
   to its own origin. Firebase Hosting forwards it to `wrapped-api`.
2. The API checks the per-IP limits, then looks in Firestore. If anyone built this
   Wrapped in the last day, it answers from the cache in about half a second.
3. Otherwise it fetches the year's monthly archives from Chess.com, **one request
   at a time**, with an honest `User-Agent` and backoff on HTTP 429.
4. The pipeline flattens the games into a star schema in DuckDB, in memory, and
   computes every slide. Openings are matched from the moves, not taken from
   Chess.com's labels.
5. The payload is validated against the JSON Schema contract, cached in Firestore
   (served for 24 hours, deleted after 30 days), and returned. A fresh build takes 5 to 14 seconds.
6. The browser plays it. If the user asks for the video, `POST /api/video`
   queues a render on Cloud Tasks, the page polls, and gets a signed download
   URL when the MP4 is in Cloud Storage.

```bash
curl -X POST https://chess-wrapped.web.app/api/wrapped \
  -H 'content-type: application/json' \
  -d '{"username": "rhythmbear1", "tz": "Africa/Lagos"}'
```

```jsonc
{
  "contract_version": "1.0.0",
  "player": { "username": "rhythmbear1", "timezone": "Africa/Lagos", "year": 2026 },
  "slides": {
    "intro":   { "games_played": 2189, "hours_played": 222.0, "days_played": 240 },
    "record":  { "overall": { "wins": 1022, "losses": 1107, "draws": 60, "win_rate": 0.4669 } },
    "persona": { "title": "The All-Rounder", "tagline": "A bit of everything, all year long." },
    "rival":   null   // not enough data: the slide is skipped
    // ...
  }
}
```

## From v1 to v2

Version 1 answered *"how am I doing?"* for one player, once a month. Version 2
answers *"show anyone their year, right now"*. The data model survived; almost
everything around it changed.

| Concern | v1 (archived in `airflow/`) | v2 (now) | Why it changed |
|---|---|---|---|
| Trigger | Monthly Airflow schedule | A request; hourly at weekends for email | People expect an answer in seconds |
| Orchestration | Airflow on Docker Compose (webserver, scheduler, worker, Redis, metadata DB) | Plain function calls, Cloud Tasks, Cloud Scheduler | A few steps in a row don't need a workflow engine |
| Storage | Bronze JSON → silver Parquet → gold → Postgres | Gold Parquet for subscribers only; Firestore cache | Raw copies were never read again; visitors' data needn't be kept |
| Transform | DuckDB + Python UDFs | DuckDB SQL, tested, results mapped in one place | Same engine; the fixes needed one home |
| Data model | Star schema | Star schema, grain `(game_url, username)` | Kept: the Wrapped and the weekly email must agree |
| Output | Power BI dashboard | Slides, MP4, email | A dashboard suits one analyst, not a shareable story |
| Infrastructure | Docker Compose and the Azure portal | Terraform; deploys from GitHub Actions | Rebuildable and reviewable |
| Cost when idle | Airflow and Postgres always on | About zero | Free tiers cover a hobby's traffic |

### The bug the rebuild found

The old pipeline mapped `timeout` to a win and `abandoned` to a draw. On the
same 514 games from January 2024:

| | Wins | Losses | Draws | Win rate |
|---|---|---|---|---|
| v1 | 388 | 112 | 14 | **75%** |
| v2 | 271 | 239 | 4 | **53%** |

A coin-flip month had looked like a great one. Results are now mapped in exactly
one place ([`dim_results.sql`](pipeline/chess_pipeline/sql/dim_results.sql)), and
a test pins those numbers to that real archive month.

The v1 README's own "lessons learned" (query storage directly with DuckDB, drop
the separate warehouse) are what v2 does.

## Engineering decisions

- **The contract is the boundary.** The site and the video read only the payload
  defined in [`pipeline/contracts/wrapped_stats.schema.json`](pipeline/contracts/wrapped_stats.schema.json),
  with matching TypeScript types and generated examples. Changes go schema →
  `stats.py` → TypeScript → examples, with a semver bump, and tests fail on drift.
  The frontend was built against example payloads before the API existed.
- **Be a good API citizen.** Chess.com answers parallel requests with 429, so all
  fetches are serial, identified, and retried with backoff. No HTML scraping.
- **Partitions follow Chess.com's archive months**, not UTC months derived from
  timestamps, because archives don't line up with UTC.
- **Slow work never blocks a request.** Backfills and renders go through Cloud
  Tasks to private services that only accept calls signed by the queue's service
  account (OIDC). Videos are content-addressed (`<user>_<year>_<hash>.mp4`), so a
  repeat request costs nothing and a changed Wrapped never serves a stale video.
- **Abuse limits that actually work behind a CDN.** Through Firebase Hosting, the
  client IP arrives as `<visitor>, <Google proxy>` in `X-Forwarded-For`. The API
  steps past the proxy only when it's in Google's published ranges, so per-IP
  limits count visitors, not proxies.
- **Privacy by timer.** No accounts, cookies or analytics. Cached Wrappeds, render
  records and MP4s expire after 30 days (Firestore TTL and bucket lifecycle rules),
  logs keep only hashed IPs, and subscribers can delete everything from any email.
  See [/privacy](https://chess-wrapped.web.app/privacy).
- **Keep it simple.** No Airflow, no dbt, no always-on database. One Python
  library is shared by the API, the worker and the tests.

## Tech stack

| Layer | Tools |
|---|---|
| Data | Python 3.12, DuckDB 2.0, PyArrow, JSON Schema |
| API | FastAPI, Uvicorn, httpx |
| Frontend | React 19, TypeScript, Vite, `@remotion/player` |
| Video | Remotion 4 (`@remotion/renderer` on Cloud Run) |
| Cloud | Cloud Run, Firestore, Cloud Storage, Cloud Tasks, Cloud Scheduler, Firebase Hosting, Artifact Registry |
| Email | Resend |
| Infra and CI/CD | Terraform, GitHub Actions with Workload Identity Federation (no service-account keys) |

## Repository layout

| Path | What |
|---|---|
| [`pipeline/`](pipeline/) | Chess.com client, star schema transform, Wrapped and weekly-report builders, data contracts. 124 tests |
| [`api/`](api/) | FastAPI service (`wrapped-api`) and the private worker (`wrapped-worker`). 104 tests |
| [`web/`](web/) | The site: landing, loading, the Wrapped, empty and error states, video download and share, weekly sign-up, privacy page |
| [`video/`](video/) | Remotion compositions shared by the site's player and the render service |
| [`render/`](render/) | Private render service (Node + Remotion) that writes the MP4 |
| [`infra/`](infra/) | Terraform for every GCP resource |
| [`design/`](design/) | Source of the design canvas (look and copy) |
| [`docs/`](docs/) | [Handoff notes and decisions](docs/HANDOFF.md) and an [illustrated architecture guide](docs/architecture/index.html) |
| [`airflow/`](airflow/README.md) | Version 1 (Airflow, Azure, Postgres, Power BI). Reference only |
| [`dev_files/Data/`](dev_files/Data/) | Real archive months, Jan–Apr 2024 (514 games in January), the fixtures for the tests and contract examples |

Each folder has its own README with the details.

## Run it locally

Requires Python 3.12 and Node 22.

```bash
# The pipeline and its tests
cd pipeline && pip install -r requirements.txt && python -m pytest -q

# Build a Wrapped from the fixture month, no network needed
python pipeline/run_local.py --username rhythmbear1 --tz Africa/Lagos dev_files/Data/2024-01/games.json

# The API and its tests
cd api && pip install -r requirements.txt && python -m pytest -q tests

# The site, with /api proxied to the deployed API
npm install
npm run dev

# Preview the video in Remotion Studio
cd video && npm run studio
```

More commands (live Chess.com smoke test, email preview, local MP4 render) are in
[`CLAUDE.md`](CLAUDE.md) and the folder READMEs.

## Deploying

Infrastructure is applied with Terraform from [`infra/`](infra/) (state in GCS).
Application deploys run from GitHub Actions on pushes to `main`, authenticating
with Workload Identity Federation:

| Workflow | Does |
|---|---|
| [`ci.yml`](.github/workflows/ci.yml) | Pipeline and API tests, TypeScript checks (also on pull requests) |
| [`deploy-api.yml`](.github/workflows/deploy-api.yml) | Builds the API image, deploys `wrapped-api` and `wrapped-worker` |
| [`deploy-render.yml`](.github/workflows/deploy-render.yml) | Builds and deploys `wrapped-render` |
| [`deploy-web.yml`](.github/workflows/deploy-web.yml) | Builds the site, deploys to Firebase Hosting, smoke-tests it |

## Cost

Cloud Run bills only while handling a request, so idle costs nothing. The monthly
free tier covers roughly 1,200 video renders or 10,000+ fresh Wrapped builds.
Guard rails if it ever goes viral: at most 3 API instances, 2 renders at once,
per-IP limits on builds, renders and sign-ups, and a monthly budget alert.

## Further reading

- [`docs/architecture/index.html`](docs/architecture/index.html): the whole system
  explained with diagrams and examples, written for a junior developer. Download
  it and open it in a browser.
- [`docs/HANDOFF.md`](docs/HANDOFF.md): decisions, trade-offs and the build checklist.
- [`pipeline/contracts/`](pipeline/contracts/): the data contracts and example payloads.

---

Chess Wrapped is a personal project and is not affiliated with, or endorsed by,
Chess.com. Game data comes from Chess.com's public API.
