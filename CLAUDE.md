# Chess Wrapped (GCP rebuild of the Chess.com pipeline)

A user types a Chess.com username, gets a "Wrapped" of their year (slides in the
browser, later a downloadable 9:16 video), and can subscribe to a weekly email
review. Owner: Emmanuel Adepoju. Full context, decisions and the go-live
checklist: **docs/HANDOFF.md**. Read it before starting work.

## Layout

| Path | What | Status |
|---|---|---|
| `pipeline/` | Python transform: raw Chess.com JSON -> star schema -> Wrapped payload and weekly report | Built, 124 tests (+1 opt-in live GCS) |
| `pipeline/contracts/` | Data contracts: Wrapped (JSON Schema, TS types, examples) and weekly report (schema, examples) | both v1.0.0 |
| `api/` | FastAPI on Cloud Run: Wrapped (Firestore cache), subscriptions (double opt-in, Resend), rate limits; plus the private worker (`ROLE=worker`): backfills and the Saturday email | Built (C1, C3, C4, B4, E1-E3, video), 98 tests, deployed as `wrapped-api` and `wrapped-worker` |
| `infra/` | Terraform for the shared GCP pieces | Applied |
| `video/` | Remotion template that renders the payload as a 9:16 video | Built, renders |
| `render/` | Private Cloud Run service (Node + Remotion) that renders the MP4 for download/share, fed by Cloud Tasks | Built, deployed as `wrapped-render` |
| `web/` | The site (Vite + React + TS): landing, loading, the Wrapped in `@remotion/player`, empty/error states, weekly sign-up | Built (D1–D8), live on Firebase Hosting: https://chess-wrapped.web.app |
| `design/canvas/` | Source of the Claude Design canvas (look and copy for the frontend) | Reference |
| `airflow/` | The old Airflow + Postgres pipeline | Reference only, don't extend |
| `dev_files/Data/2024-0[1-4]/games.json` | Real archive months for `rhythmbear1` (514 games in January, 1,162 in Jan–Apr) used by the tests and examples. Record more with `pipeline/tests/record_chesscom.py --months` | Fixture |

Also built: `pipeline/chess_pipeline/extract.py` (Chess.com client) and `infra/`
(Terraform, applied to project `eternal-centaur-433623-m1`, state in
`gs://expanded-origin-396006-tfstate/chess-wrapped/`).

Emails (confirmations, the weekly review) send from
`chesswrapped@mail.meetremi.me`, verified in Resend (`email_from` in `infra/terraform.tfvars`).

## Commands

```bash
cd pipeline && pip install -r requirements.txt && python -m pytest -q
cd api && pip install -r requirements.txt && python -m pytest -q tests
python pipeline/run_local.py --username rhythmbear1 --tz Africa/Lagos dev_files/Data/2024-01/games.json
CHESSCOM_CONTACT=you@example.com python pipeline/smoke_extract.py --username rhythmbear1 --year 2025 --tz Africa/Lagos  # live
python pipeline/contracts/make_examples.py      # after changing stats.py or weekly.py
cd api && python -m app.weekly_email ../pipeline/contracts/examples/weekly/new_peak.json > /tmp/week.html  # preview the email
npm install                                      # repo root: npm workspaces video + web
npm run dev                                      # the site, /api proxied to the deployed API
cd video && npm run studio                       # preview the video
npm run render:local -w render -- full /tmp/w.mp4  # the MP4 as the render service makes it (after npm run bundle -w render)
REMOTION_BROWSER=/usr/bin/google-chrome npm run render   # sandbox without Remotion's Chrome
```

## Rules

- **The contract is the boundary.** Frontend and video read only the payload in
  `pipeline/contracts/wrapped_stats.schema.json`. Change schema -> `stats.py` ->
  `wrapped-stats.ts` -> regenerate examples, in that order, and bump the version
  (new field = minor, rename/remove = major). Tests fail on drift.
- **A null slide is skipped**, never shown empty. Thresholds live in `stats.THRESHOLDS`.
- **Chess.com API:** requests strictly one at a time (parallel requests get 429),
  honest `User-Agent` with contact email, retry with backoff on 429. Never scrape
  chess.com HTML.
- **Results:** `timeout` and `abandoned` are losses (the old pipeline counted them
  as win/draw). `dim_results.sql` is the only mapping.
- **Openings** come from matching moves against `pipeline/chess_pipeline/data/openings.csv`,
  not from Chess.com's ECO URLs.
- **Partitions** are keyed on the Chess.com archive month passed in, never derived
  from `end_time_utc` (archives don't follow UTC months).
- **Fact grain** is `(game_url, username)`. Dims are static; user jobs write only
  their own `user=<u>/year=/month=` partition.
- Times shown to users are local to the player's timezone (`end_time_local`).
- DuckDB is pinned to 2.0.x: use `con.sql(..., params=...)` and `.to_arrow_table()`;
  relations have no `fetchone()`.
- Keep it simple: no Airflow, no dbt, no always-on database. Scale to zero.
- Public site copy says "not affiliated with Chess.com"; don't use "Chess.com
  Wrapped" as the product name.
