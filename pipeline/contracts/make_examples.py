"""Regenerate contracts/examples/*.json from the sample games.

    python contracts/make_examples.py
"""

import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

from chess_pipeline import build_fact_games  # noqa: E402
from chess_pipeline.stats import build_wrapped  # noqa: E402

SAMPLE = HERE.parents[1] / "dev_files" / "Data" / "2024-01" / "games.json"
USER, TZ = "rhythmbear1", "Africa/Lagos"

# name -> (which games, which year to build for)
CASES = {
    "full": (slice(None), 2024),
    "casual": (slice(None, None, 8), 2024),  # every 8th game, ~65 games
    "sparse": (slice(0, 6), 2024),
    "no_games": (slice(None), 2025),
}


def build_examples() -> dict[str, dict]:
    games = json.loads(SAMPLE.read_text())
    out = {}
    for name, (sl, year) in CASES.items():
        fact = build_fact_games(games[sl], USER, TZ, 2024, 1)
        out[name] = build_wrapped(fact, USER, year, TZ)
    return out


if __name__ == "__main__":
    for name, payload in build_examples().items():
        path = HERE / "examples" / f"{name}.json"
        path.write_text(json.dumps(payload, indent=2) + "\n")
        print(f"wrote {path.relative_to(HERE.parent)}")
