"""Regenerate contracts/examples/*.json (Wrapped) and examples/weekly/*.json from the sample games.

    python contracts/make_examples.py
"""

import json
import sys
from datetime import date
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

from chess_pipeline import build_fact_games  # noqa: E402
from chess_pipeline.stats import build_wrapped  # noqa: E402
from chess_pipeline.weekly import build_weekly  # noqa: E402

SAMPLE = HERE.parents[1] / "dev_files" / "Data" / "2024-01" / "games.json"
USER, TZ = "rhythmbear1", "Africa/Lagos"

# name -> (which games, which year to build for)
CASES = {
    "full": (slice(None), 2024),
    "casual": (slice(None, None, 8), 2024),  # every 8th game, ~65 games
    "sparse": (slice(0, 6), 2024),
    "no_games": (slice(None), 2025),
}

# name -> (which games, last day of the week). One per insight the sample can show.
WEEKLY_CASES = {
    "new_peak": (slice(None), date(2024, 1, 26)),
    "rating_swing": (slice(None), date(2024, 1, 19)),
    "win_streak": (slice(None), date(2024, 1, 5)),
    "quiet": (slice(None, None, 8), date(2024, 1, 12)),  # 6 games: no best/worst opening
    "no_games": (slice(None), date(2024, 3, 1)),
}


def build_examples() -> dict[str, dict]:
    games = json.loads(SAMPLE.read_text())
    out = {}
    for name, (sl, year) in CASES.items():
        fact = build_fact_games(games[sl], USER, TZ, 2024, 1)
        out[name] = build_wrapped(fact, USER, year, TZ)
    return out


def build_weekly_examples() -> dict[str, dict]:
    games = json.loads(SAMPLE.read_text())
    return {
        name: build_weekly(build_fact_games(games[sl], USER, TZ, 2024, 1), USER, end, TZ)
        for name, (sl, end) in WEEKLY_CASES.items()
    }


if __name__ == "__main__":
    for name, payload in build_examples().items():
        path = HERE / "examples" / f"{name}.json"
        path.write_text(json.dumps(payload, indent=2) + "\n")
        print(f"wrote {path.relative_to(HERE.parent)}")
    (HERE / "examples" / "weekly").mkdir(exist_ok=True)
    for name, payload in build_weekly_examples().items():
        path = HERE / "examples" / "weekly" / f"{name}.json"
        path.write_text(json.dumps(payload, indent=2) + "\n")
        print(f"wrote {path.relative_to(HERE.parent)}")
