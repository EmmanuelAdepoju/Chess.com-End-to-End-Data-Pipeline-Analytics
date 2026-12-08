# Chess Wrapped — handoff to Claude Code

Written 4 Dec 2026 at the end of the design-and-build session in claude.ai.
Branch: `gcp-wrapped-transform` (3 build commits + this handoff, on top of `main`).

Contents:
1. [What we're shipping](#1-what-were-shipping)
2. [Target architecture](#2-target-architecture)
3. [What's built, piece by piece](#3-whats-built-piece-by-piece)
4. [Decisions and why](#4-decisions-and-why)
5. [Things the data taught us](#5-things-the-data-taught-us)
6. [Go-live checklist (v1)](#6-go-live-checklist-v1)
7. [After launch](#7-after-launch-v11-and-later)
8. [Open questions for Emmanuel](#8-open-questions-for-emmanuel)
9. [Known limits](#9-known-limits-of-whats-built)

---

## 1. What we're shipping

**v1 = "live":**
- A website where anyone types a Chess.com username and gets their **Wrapped
  for the year**: an animated slide sequence played in the browser.
- **Subscribers:** a user can leave an email. We backfill their games, store
  them, and send a **weekly review email** while they're active.

**v1.1 and later (iterate after launch):** share card image, direct uploads to
socials, more slides, music. See §7. (The downloadable, shareable MP4 was
brought forward into v1, Dec 2026.)

Constraints that shaped everything: simple to run, scales to zero when idle,
one person maintains it, cheap. It's also a portfolio piece, so the code and
README should read well.

## 2. Target architecture

```
Browser (Vite + React, Firebase Hosting)
  │  POST /api/wrapped {username, tz}       (Hosting rewrites /api/** to Cloud Run)
  ▼
Wrapped API (Cloud Run, Python, FastAPI)
  ├─ Firestore: wrapped_cache, users, jobs
  ├─ Chess.com PubAPI: archives, fetched one at a time
  ├─ pipeline/: build_fact_games -> build_wrapped  (in memory)
  └─ GCS: videos/<user>_<year>_<hash>.mp4
Browser plays the payload with @remotion/player using the SAME components as video/

Subscriber path
  POST /api/subscribe -> confirm -> Firestore users/<u> -> Cloud Tasks -> worker: backfill
  Cloud Scheduler (hourly, Fri-Sun UTC) -> worker: for subscribers past Saturday
      08:00 local, fetch since watermark, write gold partitions in GCS, build the
      weekly report, send the email (the worker is one private Cloud Run service)

Video path
  POST /api/video -> Cloud Tasks -> wrapped-render (Cloud Run, Node + Remotion) -> GCS MP4
  the page polls POST /api/video -> signed link (download) or the file (Web Share on phones)
```

**Why the browser uses `@remotion/player` instead of a separate slide UI:** the
video components in `video/src/slides/` already animate the payload. Playing
them live in the page gives the Wrapped instantly with no server render, and
the MP4 is then a render of exactly what the user already saw. One set of
components, two outputs. Set `video/` up as a shared package (npm workspaces)
that the frontend imports.

## 3. What's built, piece by piece

### 3.1 `pipeline/chess_pipeline/pgn.py`: PGN parser
- `parse_pgn(pgn) -> ParsedPGN` with `headers`, `moves` (SAN, in ply order) and
  `clocks` (seconds left after each ply, or `None`).
- Works on tokens: each `{...}` comment is attached to the move just before it,
  move numbers (`1.`, `1...`, `1.e4`) are stripped, and result tokens and `$n`
  annotations are skipped.
- **Why token-based:** the first regex version keyed on move numbers. Black's
  moves only have a `1...` prefix when a clock comment comes before them, so in
  PGNs without clocks (daily games) half the moves vanished. The tests cover both.
- `last_clock(color)`, `start_time_utc()` (from `UTCDate`/`UTCTime`), and
  `numbered_moves()` (same format as `openings.csv`).

### 3.2 `pipeline/chess_pipeline/openings.py`: opening names
- `OpeningBook` loads `data/openings.csv` (3,513 lines, columns `eco_family, eco, name, pgn`).
  `match(moves)` returns the **longest CSV line the game starts with**.
- `opening_id` = the first 16 characters of the md5 of the line's `pgn`. The
  `pgn` column is unique; names are not (3,107 distinct).
- Names split on the first `:` into `family` and `variation`. Every row follows
  that format, which is the whole point.
- **Why not Chess.com's ECO URL:** its slugs don't line up with any single
  openings list (Emmanuel hit this in v1), and the old code scraped chess.com
  HTML once per URL. Matching on moves is offline, fast and consistent. It
  named all 514 sample games. Chess.com's URL is kept as `eco_url` for linking
  out. Names can differ from Chess.com's (e.g. Reti vs Zukertort); that's accepted.
- **Limit:** move-order matching misses transpositions. The fix is position
  matching (replay with `python-chess`, compare positions); not needed for v1.

### 3.3 `pipeline/chess_pipeline/transform.py` + `sql/`: star schema
- `stage_games(raw) -> pyarrow.Table`: one neutral row per game (both sides,
  parsed clocks, opening_id, ECO). This is the Python half.
- `build_fact_games(raw, username, tz, archive_year, archive_month)` registers
  the staged table in DuckDB and runs `sql/fact_games.sql`. This is the SQL half.
- **fact_games** (one row per `(game_url, username)`):
  - Perspective columns from the player's side (`color`, `rating`, `opponent_*`,
    `result_code`, clocks, accuracy).
  - Time control folded in: `time_class`, `time_control`, `time_control_label`
    (`2|1`, `10`, `3 day`).
  - Timestamps: `start_time_utc`, `end_time_utc`, `end_time_local`, `date_key`
    (local yyyymmdd), `duration_secs`.
  - Opening: `opening_id`, `eco`, `eco_url`.
  - The game: `full_moves`, `final_fen`, `moves`.
  - Partition and lineage: `archive_year/month`, `user_timezone`, `ingested_at`.
- **Filtered out:** variants (`rules != 'chess'`), and games the user didn't play.
- **Static dims** (built once, never written by user jobs):
  - `dim_results` (`sql/dim_results.sql`): result_code → win/loss/draw, with the fix below.
  - `dim_openings`: from the CSV.
  - `dim_date` (`sql/dim_date.sql`): a 2007–2035 calendar keyed on local date.
- `dim_users` lives in **Firestore** (`users/<username>`), not Parquet. It's
  written by the API.
- The old `dim_time_control` was folded into the fact table. Its old UDF would
  have crashed on daily controls like `1/259200`.

### 3.4 `pipeline/chess_pipeline/storage.py`: gold layer
- Layout:
  ```
  <root>/gold/dim_openings.parquet, dim_results.parquet, dim_date.parquet
  <root>/gold/fact_games/user=<u>/year=<yyyy>/month=<mm>/games.parquet
  ```
- One file per user per archive month. A rerun overwrites exactly that file, so
  it's idempotent and there's no read-union-dedup-rewrite of a shared table.
  Signup backfills and the weekly job can't clash.
- `STORAGE_ROOT` is a local folder in dev and `gs://bucket` in the cloud.
- **The gs:// branch is untested and uses HMAC keys.** On Cloud Run, replace it
  with `pyarrow.fs.GcsFileSystem()` and Application Default Credentials (no
  keys to manage). Checklist item B3.

### 3.5 `pipeline/chess_pipeline/stats.py`: the Wrapped payload
- `build_wrapped(fact, username, year, tz) -> dict` matching the contract.
  It joins dims in a temp view `g` filtered to `year(end_time_local) = year`.
- One function per slide. Each returns an object, or `None` when the data is
  too thin. Cut-offs live in `THRESHOLDS` (min 10 games for most slides, rival
  needs ≥3 games against one opponent, accuracy needs ≥10 reviewed games, etc.).
- Under 10 games, only `intro`, `formats` and `record` are filled. With no
  games at all, `slides` is null.
- **Persona:** first matching rule wins. `speed_demon` (≥50% bullet),
  `night_owl` (≥40% of games 22:00–04:00), `specialist` (≥40% of games in one
  family), `giant_slayer` (≥15% of wins vs +100 opponents), `grinder`
  (average ≥45 moves), else `all_rounder`. These rules are placeholders to tune
  once real users come in.
- **Tilt:** win rate on the next game in the same session (gap ≤15 min, live
  games only), after a win vs after a loss. Each side needs ≥20 games.

### 3.6 `pipeline/contracts/`: the data contract (v1.0.0)
- `wrapped_stats.schema.json` (JSON Schema 2020-12) is the source of truth.
- `wrapped-stats.ts` mirrors it for the frontend and video.
- `CONTRACT.md` is the design brief: slides, when they appear, rules.
- `examples/` holds `full.json` (514 games, every slide), `casual.json` (65
  games, 4 null slides), `sparse.json` (6 games) and `no_games.json`.
- `make_examples.py` regenerates the examples.
- **Tests** (`tests/test_contract.py`) check that the backend output validates,
  that the committed examples match `stats.py`, that the schema rejects
  missing or unknown slides, and that the TS `Slides` keys equal the schema's.

### 3.7 `pipeline/run_local.py` and tests
- `run_local.py` runs saved archive files end to end. The folder name `YYYY-MM`
  is the partition key.
- 29 tests: PGN, openings, transform (W/L/D counts, foreign keys resolve,
  timezone, clocks, two subscribers per game, variants dropped, idempotent
  rewrite) and the contract.

### 3.8 `video/`: Remotion template
- Composition `Wrapped`: 1080×1920, 30 fps, props `{stats: WrappedStats}`.
  `calculateMetadata` sets the length from the slides that aren't null.
  `WrappedCasual` demos the shorter version.
- 8 slides in `src/slides/slides.tsx`:
  1. intro
  2. formats + record
  3. rating journey (the biggest change is the hero)
  4. openings
  5. when you play
  6. giant slayer, with a board drawn from FEN and flipped to the player's colour
  7. how you win + clutch
  8. persona share card
- Not in the video yet: streaks/tilt, rival, accuracy.
- Fonts are bundled from `@fontsource`, so rendering needs no network.
- Measured: the 33.5 s demo rendered in ~85 s on 2 vCPUs (sandbox, veryfast preset).
- `remotion.config.ts` honours `REMOTION_BROWSER` for an installed Chrome.
- Licence: Remotion is free for individuals and companies of ≤3 people.

### 3.9 `design/canvas/`: Claude Design source
- Canvas: https://claude.ai/artifact/1JU44HZPhX6jdKzRcfWjk4. The `.dc.html`
  files here are a snapshot of its source; the canvas is the live version.
- 405×720 frames:
  - `Main` (landing: username field, "Wrap my year", weekly-email checkbox)
  - `S01–S05` (intro, rating, openings, giant slayer, persona)
  - `Empty-NoGames`
- **Look:** background `#101114`, cards `#1A1C22`, text `#F3EFE6`, accent amber
  `#FFB547`, secondary blue `#7C9CFF`, green `#5FD3A3`, orange `#FF8A5C`.
  Headings Space Grotesk 700, body Inter.
- Copy notes: "Unofficial · for Chess.com players", "[YOUR DOMAIN] · not
  affiliated with Chess.com".

### 3.10 What's NOT built
*(As of the first handoff. Since built: the Chess.com client, the API and
worker, the site, the weekly email, the render service, Terraform, CI and
Dockerfiles. See `api/`, `web/`, `render/` and `infra/` READMEs.)*
- `airflow/` is untouched and should stay as reference (or move to `legacy/`).

## 4. Decisions and why

| Decision | Why |
|---|---|
| GCP serverless (Cloud Run, Firestore, GCS, Cloud Tasks, Scheduler) | Scales to zero; one person can run it |
| No Airflow, no dbt, no Postgres | Simplicity over orchestration; DuckDB in-process is enough |
| Keep the star schema | Wrapped and the weekly report must compute from the same model, or the numbers disagree |
| Fact grain `(game_url, username)` | Two subscribers can play each other |
| Partition by archive month passed in | Re-fetch = overwrite one file; archive months ≠ UTC months |
| Wrapped for non-subscribers is in memory only | Only subscribers' games are stored (project brief) |
| Backfill on signup: from 1 Jan this year; if joining Jan–Mar, from 1 Jan last year | Always ≥3 months of history; caps signup at ~15 archive calls |
| Calendar rule, not activity-based | Simple and predictable (Emmanuel's call) |
| Opening names from moves + CSV | Uniform names; no scraping |
| Browser plays `@remotion/player`; MP4 later | Instant result, one component set |
| Firestore for users/jobs/cache | Serverless, free tier, real-time listener for job status |
| `/api/wrapped` stays synchronous, no job queue (C2, Dec 2026) | Measured on Cloud Run: heaviest account (5,771 games) 13.9 s, typical 5–8 s; 120 s timeout |
| Rate limits in instance memory, not Firestore (C4, Dec 2026) | Free and no added latency; the limit x 3 instances is acceptable. 20 req/min and 10 fresh builds/hour per IP |
| Backfill queued at confirmation, not at subscribe (C3, Dec 2026) | Unconfirmed addresses never cause Chess.com traffic or stored games |
| Email links open a page with a button; only POST acts (C3, Dec 2026) | Mail scanners prefetch links and would confirm or unsubscribe people |
| Backfill runs in a private worker service fed by Cloud Tasks (B4, Dec 2026) | Same image as the API (`ROLE=worker`); queue concurrency 1 keeps Chess.com traffic serial; Cloud Run IAM, not app code, guards it |
| GCS through pyarrow + ADC, no HMAC keys (B3, Dec 2026) | No secrets to manage; same code locally and on Cloud Run |
| The site plays the Wrapped with `@remotion/player`, loaded on demand (D, Dec 2026) | Same composition as the MP4; landing page ~75 KB gzipped, the player chunk (~120 KB) is fetched while the API works |
| `POST /api/wrapped` takes an optional `year`: the default or the one before only (D5, Dec 2026) | The empty state's "see last year's instead"; any other year is refused, so the cache can't be filled with old years |
| Weekly email runs on the private worker, not a separate Cloud Run Job (E1, Dec 2026) | One instance, one request at a time: backfills and weekly fetches never call Chess.com at once. Nothing extra to deploy |
| Sent Saturday 08:00 subscriber-local; Scheduler calls hourly Fri–Sun UTC (E1, Dec 2026) | Saturday 08:00 falls between Fri 18:00 UTC (UTC+14) and Sat 20:00 UTC (UTC−12); the spare hours retry a failed run, until Monday 00:00 local |
| Never sent twice: `last_report_week` per user, plus a Resend idempotency key per user and week (E1, Dec 2026) | The key covers a crash between sending and recording. Verified live: a forced rerun produced no second email |
| Quiet week = no email; 4 in a row mark the subscriber paused; the next week with games resumes (E3, Dec 2026) | Emmanuel's rule. A quiet week costs two Chess.com requests (archives list + an ETag 304) and no gold read |
| MP4 download in v1, rendered on a private Cloud Run service from the same `Wrapped` composition (Dec 2026) | Emmanuel asked for download and share. 4 vCPU renders a full Wrapped in ~37 s, so the page can wait for it; no job system, the page polls `POST /api/video` |
| Videos named by a hash of the payload, `videos/<user>_<year>_<hash>.mp4` (Dec 2026) | A repeat request is a lookup and a retried task a no-op; new games give a new file. No job ids to track; Firestore `renders/` only stops polling from queueing twice |
| Signed links (1 h) from `cw-api` via IAM signBlob, no key file (Dec 2026) | The bucket stays private; `Content-Disposition: attachment` names the download |
| Share the file on phones with the Web Share API, fetched before the tap (Dec 2026) | A share needs a fresh tap; the file is ~1.2 MB, so fetching it as soon as it's ready is cheap. Desktop gets the download link |
| Firebase Hosting on the free `chess-wrapped.web.app` for now (Dec 2026) | No domain bought yet; `/api/**` rewrites to Cloud Run, so no CORS. A custom domain can be added later |
| Wrapped cache payload in the Firestore doc, not GCS (Dec 2026) | ~10 KB per payload; one read per hit (0.5 s vs 1.0 s), 50k free reads/day; TTL policy replaces the bucket lifecycle |

## 5. Things the data taught us

- **The old results mapping inflated win rates.** `timeout` and `abandoned`
  were Win and Draw; they're losses. January 2024: old 388/112/14 W/L/D,
  correct 271/239/4 (75% → 53%).
- **Archive months aren't UTC months.** The 2024-01 archive holds 4 games that
  ended 1 Feb between 06:31 and 07:44 UTC. Guess: Chess.com buckets by US time.
  So never derive partitions from `end_time_utc`. When building a Wrapped for
  year Y, also fetch `(Y-1)-12` and `(Y+1)-01` if they exist, and let the
  local-year filter decide. That's two cheap extra calls.
- **Accuracy is sparse.** Only 37 of 514 games had it (only reviewed games do).
- **Fun finding:** in the demo data the player wins *more* right after a loss
  (57% vs 48%), so the tilt copy needs both directions.

## 6. Go-live checklist (v1)

Each item ends with how to know it's done. Order matters within a phase;
phases B–D can overlap once A is done.

### A. Ground work
- [ ] **A1. Get the branch on GitHub.** Push was blocked from claude.ai (the
  Claude GitHub App isn't installed on the repo). Apply the bundle or patch
  locally, push `gcp-wrapped-transform`, open a PR to `main`.
  *Done: PR open, CI green.*
- [ ] **A2. CI** (GitHub Actions): `pytest` in `pipeline/`, `npx tsc` in
  `video/`, and later the API tests. *Done: runs on every PR.*
- [ ] **A3. GCP project + billing + budget alert** (start at $10/month with
  alerts at 50/90/100%). Region close to users and Chess.com's API:
  `europe-west1` or `us-central1`.
- [ ] **A4. Terraform skeleton** (`infra/`). Remote state in GCS, and:
  - Artifact Registry
  - service accounts per service, least privilege
  - Firestore (native mode)
  - buckets: `<proj>-gold` (versioning off) and `<proj>-wrapped` (lifecycle:
    delete after 30 days)
  - Secret Manager (email API key)

  *Done: `terraform apply` from a clean checkout works.*
- [ ] **A5. Decide the open questions in §8** that block the build: product
  name/domain, email provider, the definition of "active".

### B. Pipeline: from files to live Chess.com data
- [ ] **B1. `pipeline/chess_pipeline/extract.py`, the Chess.com client.**
  - `player_exists(u)`: GET `/pub/player/{u}`; a 404 means unknown user.
  - `archives(u)`: GET `/pub/player/{u}/games/archives`, which lists the
    months the user played.
  - `fetch_month(url)`.
  - Rules: serial calls only; `User-Agent: chess-wrapped/1.0 (contact: <email>)`;
    retry 429 and 5xx with exponential backoff (max ~5); timeouts; keep `ETag`
    and send `If-None-Match` on re-fetch (Chess.com returns 304).
  - Tests use recorded responses; no live calls in CI.
  - *Done: fetches a full year for a real user in a smoke script.*
- [ ] **B2. Months for a Wrapped year**: Y-01..Y-12 plus (Y-1)-12 and (Y+1)-01
  when listed (see §5). Each month goes through `build_fact_games` with its
  archive year/month. Concatenate, then `build_wrapped`.
- [ ] **B3. Rewrite `storage.py`'s GCS path** with `pyarrow.fs.GcsFileSystem`
  plus ADC; drop the HMAC secret. Reads for weekly stats: `pyarrow.dataset`
  over `fact_glob`, registered in DuckDB. *Done: integration test against a
  test bucket.*
- [ ] **B4. Backfill function.** Implement
  `backfill_start(signup_date)` (§4 rule) and `months_to_fetch(archives, signup)`
  (the code sketch was agreed in chat). Write each month's partition, then set
  the watermark on the Firestore user: last archive month plus the max
  `end_time_utc`.
- [ ] **B5. Weekly report contract and builder.** The weekly email has no
  contract yet; design it like the Wrapped one.
  - Proposed: `build_weekly(fact, username, start, end, tz)`.
  - Fields: games, W/L/D, rating change per time class, best and worst
    opening of the week, longest streak, and one "insight" line (e.g. the
    French at 47%).
  - Add a schema and examples.
  - *Done: schema + tests + example email rendered from it.*

### C. Wrapped API (Cloud Run, Python 3.12, FastAPI)
- [ ] **C1. `POST /api/wrapped {username, tz}`**
  1. Normalise the username (lowercase) and validate `tz` (IANA).
  2. Return the cached result if Firestore `wrapped_cache/<u>_<year>` is
     under 24 h old (payload stored in GCS).
  3. Otherwise run B1/B2 in memory, validate against the schema (fail closed),
     write `stats/<u>_<year>.json`, write the cache doc, return the payload.

  Errors: 404 unknown user, 429 our rate limit, 503 when Chess.com is down
  (friendly copy for each). *Done: returns `full.json`-shaped payload for real users.*
- [ ] **C2. Measure latency** for a heavy account (2,000+ games/year).
  - If p95 > ~25 s, switch C1 to a job: return `job_id` and let the frontend
    listen on Firestore `jobs/<id>`. Don't build that until it's measured.
  - Set the Cloud Run request timeout to 120 s.
- [ ] **C3. `POST /api/subscribe {username, email, tz}`**
  1. Create or update `users/<u>` with email, tz, status `active`,
     `subscribed_at` and `backfill_start`.
  2. Enqueue the backfill Cloud Task.
  3. Send a confirm email (double opt-in).

  Also: `GET /api/unsubscribe?token=…` and a delete-my-data path.
- [ ] **C4. Abuse limits.**
  - Cloud Run `max-instances` (e.g. 3) and concurrency.
  - A per-IP rate limit (simple Firestore or in-memory token bucket).
  - The per-username cache.
  - Keep total Chess.com traffic serial per instance.
- [ ] **C5. Dockerfile + deploy** (Cloud Build or GH Actions with Workload
  Identity Federation). Structured logs, Error Reporting.

### D. Frontend (Vite + React + TS, Firebase Hosting)
- [ ] **D1. Workspace setup:** npm workspaces `video` + `web`; `web` imports
  the slide components and `Wrapped` composition from `video`.
- [ ] **D2. Landing page** from `design/canvas/Main.dc.html`: username field,
  "Wrap my year", the subscribe checkbox and email field, "Unofficial"
  disclaimer. Mobile first; it must also work on desktop.
- [ ] **D3. Loading state** while C1 runs: an animated board plus rotating
  copy. Possibly show progress ("fetching March…") if C2 goes async.
- [ ] **D4. Wrapped player:** `@remotion/player` with
  `component={Wrapped} inputProps={{stats}}`, sized 9:16, tap to pause, and
  controls. Shows only non-null slides (already handled by `Wrapped`).
- [ ] **D5. Empty and error states:**
  - `slides: null` → `Empty-NoGames` design
  - unknown user
  - rate limited
  - Chess.com down
- [ ] **D6. Subscribe flow UI** + confirmation and unsubscribe pages.
- [x] **D7. Hosting:** Firebase Hosting with a rewrite `/api/**` → Cloud Run
  (no CORS). Custom domain + HTTPS. Basic privacy page.
  *Live (Dec 2026) at https://chess-wrapped.web.app (`firebase.json`,
  `infra/hosting.tf`). Email links use it (`PUBLIC_BASE_URL`). Behind Hosting
  the rate limiter reads the visitor from one entry further left in
  `X-Forwarded-For` (api/README, Abuse limits); verified live. Privacy page at
  `/privacy`; deploys from `main` (`deploy-web.yml`). No custom domain, by
  choice: the free `.web.app` address stays.*
- [x] **D8. Download and share the video** (pulled forward from §7).
  *Done: `render/`, `POST /api/video`, `web/src/components/VideoActions.tsx`;
  verified live.*

### E. Subscriber weekly job
- [ ] **E1. Cloud Run Job `weekly-report`, started by Cloud Scheduler.** It
  runs Monday early morning, then for each `users` doc with status `active`:
  1. Fetch archives from the watermark month to now. Always re-fetch the
     current month; its archive grows.
  2. Rewrite those partitions.
  3. Build the weekly payload for the last 7 local days.
  4. Render the email, send it, and set `last_report_week`.

  It must be idempotent: never send twice for the same week. One user's
  failure mustn't stop the rest.
- [x] **E2. Email:** provider SDK, HTML template in the Wrapped look,
  unsubscribe link in every email, SPF/DKIM/DMARC on the sending domain.
  *Done (Dec 2026): built and verified live through Resend (`api/app/weekly_email.py`,
  with List-Unsubscribe one-click headers). Sends from
  `Chess Wrapped <chesswrapped@mail.meetremi.me>` (domain verified in Resend,
  `email_from` in `infra/terraform.tfvars`); a test send was delivered before the switch.
  No mailbox behind the address yet, so replies bounce.*
- [ ] **E3. "Active" rule** (see §8) applied: e.g. skip users with no games in
  the window, and pause after N quiet weeks.

### F. Launch
- [ ] **F1. Smoke test on prod**:
  - 5 real usernames: heavy, casual, daily-only, a new account, and one with
    no games this year
  - one subscribe → backfill → manual weekly run
- [ ] **F2. Small load test**: 20 concurrent Wrapped requests with different
  users. Watch Chess.com 429s and Cloud Run latency.
- [ ] **F3. Monitoring**: uptime check on `/api/health`, log-based alert on
  5xx and on Chess.com 429 rates, budget alert confirmed.
- [ ] **F4. README rewrite** for the new architecture (portfolio-facing):
  diagram, the results-bug story, the contract-first approach.
- [ ] **F5. Announce** (LinkedIn post, Chess.com forums thread if allowed).

## 7. After launch (v1.1 and later)

1. ~~Server-rendered MP4 download.~~ Done in v1 (D8): see `render/README.md`.
2. **Share card image:** `renderStill` of the persona slide (1080×1920 and 1080×1080).
3. **Direct uploads to socials** (the Web Share API on phones is done, D8).
4. **Video slides still missing:** streaks/tilt, rival, accuracy. Plus music
   (licensed track, `-c:v copy` audio mux).
5. **Design canvas frames still missing:** formats, when you play, how you win.
6. **Position-based opening matching** (transpositions).
7. Tune persona rules and thresholds with real data.
8. Stockfish analysis (brilliancies, blunders → puzzles). Deferred since the original project.

## 8. Open questions for Emmanuel

1. **Product name + domain** (it can't be "Chess.com Wrapped").
2. **Email provider** for the weekly report and confirmations (e.g. Resend,
   SendGrid, Postmark), and the sending domain.
3. **"Active user" definition:** played in the last 7 days? 30? Pause emails
   after how many quiet weeks?
4. **Which year does the site wrap in January?** Recommendation: show last year
   until 31 Jan, then switch to the current year.
5. **Weekly email day and time:** one global time, or per user timezone?
6. **GCP region:** `europe-west1` (close to Lagos) or `us-central1` (close to
   the API).

## 9. Known limits of what's built

- `storage.py` gs:// path untested (B3 replaces it).
- Openings: transpositions missed; names can differ from Chess.com's.
- `rating` is the value in the game JSON at that game. Verify whether
  Chess.com reports pre- or post-game rating before showing "start rating"
  copy as exact.
- `hours_played` comes from PGN start/end of live games; daily games are excluded.
- Rating series is end-of-day ratings, downsampled to ≤60 points.
- Persona rules and every threshold are first guesses (Wrapped and weekly).
- "Paused" (4 quiet weeks) is recorded on the subscriber but changes nothing
  yet: quiet weeks already send nothing. It's the hook for a "we've paused
  your review" notice or a manage-page status, if wanted.
- The archive-month timezone explanation (US time) is a guess; the code
  doesn't depend on it.
- Only one real archive month exists as a fixture. Add a daily-games fixture
  and a second user before trusting edge cases.

---

Sample data for all examples: `dev_files/Data/2024-01/games.json`, Chess.com
user `rhythmbear1`, timezone `Africa/Lagos`.
