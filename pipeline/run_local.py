"""Run the transform locally against saved archive files (Layer 1 of the dev strategy).

    python run_local.py --username rhythmbear1 --tz Africa/Lagos \
        ../dev_files/Data/2024-01/games.json

Each input file must be one Chess.com archive month, in a folder named YYYY-MM
(that folder name is the partition key). Writes the gold layer to STORAGE_ROOT
(default ./local_storage).
"""

import argparse
import json
from pathlib import Path

from chess_pipeline import build_dim_date, build_dim_openings, build_dim_results, build_fact_games
from chess_pipeline.storage import STORAGE_ROOT, connect, fact_glob, write_dims, write_fact_games


def archive_month(path: Path) -> tuple[int, int]:
    year, month = path.parent.name.split("-")
    return int(year), int(month)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--username", required=True)
    ap.add_argument("--tz", default="UTC", help="IANA timezone, e.g. Africa/Lagos")
    ap.add_argument("--root", default=STORAGE_ROOT)
    ap.add_argument("files", nargs="+", type=Path)
    args = ap.parse_args()

    con = connect(args.root)
    write_dims(con, {
        "dim_openings": build_dim_openings(),
        "dim_results": build_dim_results(con),
        "dim_date": build_dim_date(con=con),
    }, args.root)

    for f in args.files:
        year, month = archive_month(f)
        raw = json.loads(f.read_text())
        raw = raw.get("games", raw) if isinstance(raw, dict) else raw  # API body or bare list
        fact = build_fact_games(raw, args.username, args.tz, year, month, con=con)
        for path in write_fact_games(con, fact, args.root):
            print(f"wrote {fact.num_rows:>5} games -> {path}")

    total = con.sql(f"SELECT count(*) FROM '{fact_glob(args.root, args.username)}'").fetchall()[0][0]
    print(f"{args.username}: {total} games in gold")


if __name__ == "__main__":
    main()
