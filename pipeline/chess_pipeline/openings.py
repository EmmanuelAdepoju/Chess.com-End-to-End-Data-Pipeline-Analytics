"""Name a game's opening from its moves, using openings.csv as the single source of truth.

Chess.com's ECO URLs don't line up with any one openings list, so we don't translate
them. Instead we find the longest line in openings.csv that the game's moves start with.
Every name in the CSV is "Family" or "Family: Variation", so the split is uniform.

Known limit: this matches on move order, so transpositions into a known line are
missed (we fall back to the shallower match). Position-based matching with
python-chess would fix that if it ever matters.
"""

import csv
import hashlib
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

DEFAULT_CSV = Path(__file__).parent / "data" / "openings.csv"


@dataclass(frozen=True)
class Opening:
    opening_id: str
    eco: str
    name: str
    family: str
    variation: str | None
    pgn: str
    plies: int


def _san_tokens(pgn: str) -> tuple[str, ...]:
    """'1. e4 e5 2. Nf3' -> ('e4', 'e5', 'Nf3')"""
    return tuple(t for t in pgn.split() if not t.rstrip(".").isdigit())


def opening_id_for(pgn: str) -> str:
    # The pgn column is unique in the CSV (names are not), so it makes a stable key.
    return hashlib.md5(pgn.encode()).hexdigest()[:16]


def _to_opening(row: dict) -> Opening:
    name = row["name"].strip()
    family, _, variation = name.partition(":")
    tokens = _san_tokens(row["pgn"])
    return Opening(
        opening_id=opening_id_for(row["pgn"]),
        eco=row["eco"],
        name=name,
        family=family.strip(),
        variation=variation.strip() or None,
        pgn=row["pgn"],
        plies=len(tokens),
    )


class OpeningBook:
    def __init__(self, csv_path: Path = DEFAULT_CSV):
        with open(csv_path, newline="", encoding="utf-8") as f:
            self.openings = [_to_opening(r) for r in csv.DictReader(f)]
        self._by_moves = {_san_tokens(o.pgn): o for o in self.openings}
        self._max_plies = max(o.plies for o in self.openings)

    def match(self, moves: list[str]) -> Opening | None:
        """Longest opening line that the game's moves start with, or None."""
        for k in range(min(len(moves), self._max_plies), 0, -1):
            hit = self._by_moves.get(tuple(moves[:k]))
            if hit:
                return hit
        return None


@lru_cache(maxsize=1)
def default_book() -> OpeningBook:
    return OpeningBook()
