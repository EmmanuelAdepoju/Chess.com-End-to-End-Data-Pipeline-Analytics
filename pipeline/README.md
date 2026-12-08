# pipeline/ — serverless transform (GCP rebuild)

Replaces the Airflow DAGs in `airflow/` (kept for reference). One transform
serves both products:

- **Wrapped** (anyone): transform a user's archives in memory, compute stats, save nothing.
- **Subscribers**: same transform; the fact rows are written to the gold layer
  (signup backfill, then a weekly job).

## Layout

```
chess_pipeline/
  extract.py       Chess.com PubAPI client: serial calls, retries, ETag re-fetch
  pgn.py           parse Chess.com PGN: headers, moves, clocks (Python)
  openings.py      name openings by matching moves against data/openings.csv
  transform.py     stage games (Python) -> star schema (DuckDB SQL)
  storage.py       local folder or gs:// bucket (pyarrow, ADC), per-user month partitions
  backfill.py      subscriber backfill: start rule, months to fetch, write partitions, watermark
  stats.py         fact_games -> Wrapped payload (see contracts/)
  sql/
    fact_games.sql one row per (game_url, username)
    dim_results.sql
    dim_date.sql
  data/openings.csv
contracts/         Wrapped data contract: schema, TS types, examples, CONTRACT.md
run_local.py       run against saved archive files
smoke_extract.py   live: fetch a real user's year -> Wrapped payload, validated
tests/             pytest, against dev_files/Data/2024-0[1-4] and recorded API responses
```

## Star schema

| Table | Grain / key | Built |
|---|---|---|
| `fact_games` | `(game_url, username)` | Per user, per archive month |
| `dim_openings` | `opening_id` (hash of the line's moves) | Once, from `openings.csv` |
| `dim_results` | `result_code` | Once, static seed |
| `dim_date` | `date_key` (player's local date, yyyymmdd) | Once, 2007–2035 calendar |
| `dim_users` | `username` | By the signup API (next step) |

All dims are static, so user jobs only ever write their own fact partitions:
`gold/fact_games/user=<u>/year=<yyyy>/month=<mm>/games.parquet`.

## Changes from the Airflow version

- **Results:** `timeout` and `abandoned` are losses (they were Win/Draw).
  On the 2024-01 sample this moves 388/112/14 W/L/D to the correct 271/239/4.
- **Openings:** matched from the game's moves against `openings.csv` instead of
  scraping chess.com per ECO URL. Uniform `Family: Variation` names; `eco_url`
  kept as a link. Doesn't detect transpositions yet.
- **Multi-user:** no hardcoded username; key is `(game_url, username)`.
- **Time:** `end_time_local` and `date_key` use the player's timezone.
- **Partitions:** keyed on the archive month passed in, not on `end_time_utc`.
  Chess.com archives don't follow UTC months (2024-01 holds games that ended
  1 Feb UTC). Re-fetching a month overwrites exactly one file, so there's no
  union + dedup + full rewrite.
- **`dim_time_control`** folded into the fact (`time_class`, `time_control`,
  `time_control_label`); daily controls like `1/259200` no longer crash.
- **Variants** (`rules != 'chess'`) are dropped.
- **Clocks** from `%clk` are kept: `clock_left_secs`, `opponent_clock_left_secs`.

## Run

```bash
pip install -r requirements.txt
python -m pytest -q
python run_local.py --username rhythmbear1 --tz Africa/Lagos ../dev_files/Data/2024-01/games.json
CHESSCOM_CONTACT=you@example.com python smoke_extract.py --username rhythmbear1 --year 2025 --tz Africa/Lagos
python tests/record_chesscom.py   # re-record the API fixtures (live calls)
```

Set `STORAGE_ROOT=gs://<bucket>` to use GCS. Auth is Application Default
Credentials (the Cloud Run service account, or `gcloud auth application-default
login` locally); no keys. Live round trip, opt-in:

```bash
GCS_TEST_ROOT=gs://<bucket> python -m pytest tests/test_storage_gcs.py
```
