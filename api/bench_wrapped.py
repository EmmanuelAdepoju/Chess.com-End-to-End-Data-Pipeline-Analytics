"""C2: time Wrapped builds for real accounts, stage by stage. Makes live Chess.com calls.

    PYTHONPATH=../pipeline python bench_wrapped.py --year 2026 rhythmbear1 hikaru

Each user runs in its own subprocess so peak memory is per build, and twice:
the first run is usually cold on Chess.com's side, the second warm.
"""

import argparse
import json
import resource
import subprocess
import sys
import time
from pathlib import Path

import pyarrow as pa

from app.wrapped import load_validator
from chess_pipeline import build_fact_games
from chess_pipeline.extract import ChessComClient
from chess_pipeline.stats import build_wrapped

TZ = "UTC"


def one(username: str, year: int, runs: int) -> None:
    validator = load_validator()
    for run in range(runs):
        t0 = time.perf_counter()
        with ChessComClient() as client:
            months = client.fetch_year(username, year)
        t1 = time.perf_counter()
        facts = [build_fact_games(m.games, username, TZ, m.archive.year, m.archive.month) for m in months]
        fact = pa.concat_tables(facts) if facts else build_fact_games([], username, TZ, year, 1)
        t2 = time.perf_counter()
        payload = build_wrapped(fact, username, year, TZ)
        t3 = time.perf_counter()
        errors = list(validator.iter_errors(payload))
        t4 = time.perf_counter()
        slides = payload["slides"] or {}
        print(json.dumps({
            "user": username,
            "run": "cold" if run == 0 else "warm",
            "months": len(months),
            "raw_games": sum(len(m.games) for m in months),
            "year_games": (slides.get("intro") or {}).get("games_played", 0),
            "fetch_s": round(t1 - t0, 1),
            "transform_s": round(t2 - t1, 1),
            "stats_s": round(t3 - t2, 1),
            "validate_s": round(t4 - t3, 2),
            "total_s": round(t4 - t0, 1),
            "peak_mb": round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024),
            "valid": not errors,
        }), flush=True)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--year", type=int, required=True)
    ap.add_argument("--runs", type=int, default=2)
    ap.add_argument("--one", action="store_true", help=argparse.SUPPRESS)
    ap.add_argument("users", nargs="+")
    args = ap.parse_args()

    if args.one:
        one(args.users[0], args.year, args.runs)
        return

    cols = ["user", "run", "months", "raw_games", "year_games", "fetch_s", "transform_s",
            "stats_s", "validate_s", "total_s", "peak_mb", "valid"]
    print(" | ".join(cols))
    for user in args.users:
        out = subprocess.run(
            [sys.executable, str(Path(__file__).resolve()), "--one", "--year", str(args.year),
             "--runs", str(args.runs), user],
            capture_output=True, text=True,
        )
        if out.returncode:
            print(f"{user}: failed: {out.stderr.strip().splitlines()[-1]}")
            continue
        for line in out.stdout.splitlines():
            row = json.loads(line)
            print(" | ".join(str(row[c]) for c in cols), flush=True)


if __name__ == "__main__":
    main()
