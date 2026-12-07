"""Live smoke test: fetch a real user's Wrapped year from Chess.com, end to end.

    CHESSCOM_CONTACT=you@example.com python smoke_extract.py --username rhythmbear1 --year 2025 --tz Africa/Lagos

Fetches the archive months (serially), builds fact_games per month, builds the
Wrapped payload and validates it against the contract. Saves nothing unless
--out is given. Makes live calls, so it's not part of the test suite.
"""

import argparse
import json
import time
from pathlib import Path

import jsonschema
import pyarrow as pa

from chess_pipeline import build_fact_games
from chess_pipeline.extract import ChessComClient
from chess_pipeline.stats import build_wrapped

SCHEMA = Path(__file__).parent / "contracts" / "wrapped_stats.schema.json"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--username", required=True)
    ap.add_argument("--year", type=int, required=True)
    ap.add_argument("--tz", default="UTC", help="IANA timezone, e.g. Africa/Lagos")
    ap.add_argument("--out", type=Path, help="write the Wrapped payload here")
    args = ap.parse_args()

    t0 = time.perf_counter()
    with ChessComClient() as client:
        months = client.fetch_year(args.username, args.year)
    t_fetch = time.perf_counter() - t0

    facts = []
    for m in months:
        fact = build_fact_games(m.games, args.username, args.tz, m.archive.year, m.archive.month)
        print(f"{m.archive.year}-{m.archive.month:02d}: {len(m.games):>5} raw -> {fact.num_rows:>5} fact rows")
        facts.append(fact)

    # No months that year still yields the contract's "no games" payload.
    fact = pa.concat_tables(facts) if facts else build_fact_games([], args.username, args.tz, args.year, 1)
    payload = build_wrapped(fact, args.username, args.year, args.tz)
    t_total = time.perf_counter() - t0

    validator = jsonschema.Draft202012Validator(
        json.loads(SCHEMA.read_text()), format_checker=jsonschema.FormatChecker()
    )
    errors = [f"{list(e.path)}: {e.message}" for e in validator.iter_errors(payload)]
    if errors:
        raise SystemExit("contract violations:\n  " + "\n  ".join(errors))

    slides = payload["slides"]
    if slides is None:
        print("\nno games that year: slides is null")
    else:
        filled = [k for k, v in slides.items() if v is not None]
        print(f"\nslides filled: {len(filled)}/{len(slides)} -> {', '.join(filled)}")
    if args.out:
        args.out.write_text(json.dumps(payload, indent=1))
        print(f"wrote {args.out}")

    print(f"{len(months)} archive calls, fetch {t_fetch:.1f}s, total {t_total:.1f}s")


if __name__ == "__main__":
    main()
