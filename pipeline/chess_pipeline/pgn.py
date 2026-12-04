"""Parse the PGN string that Chess.com returns with every game.

Pure functions, no I/O, so they're easy to test. Python handles the PGN
parsing here; the modelling (perspective, joins, dims) happens in DuckDB SQL.
"""

import re
from dataclasses import dataclass, field
from datetime import datetime, timezone

_HEADER_RE = re.compile(r'^\[(\w+) "(.*)"\]\s*$', re.MULTILINE)

# Movetext tokens: a {comment} or any run of non-space characters.
# Black's moves only carry a "1..." prefix when a comment sits before them,
# so we can't rely on move numbers to find moves.
_TOKEN_RE = re.compile(r"\{[^}]*\}|[^\s{}]+")
_MOVE_NUMBER_RE = re.compile(r"^\d+\.+")

_CLOCK_RE = re.compile(r"\[%clk (\d+):(\d+):(\d+(?:\.\d+)?)\]")

_RESULT_TOKENS = {"1-0", "0-1", "1/2-1/2", "*"}


@dataclass
class ParsedPGN:
    headers: dict[str, str]
    moves: list[str] = field(default_factory=list)          # SAN, in ply order
    clocks: list[float | None] = field(default_factory=list)  # seconds left after each ply

    @property
    def full_moves(self) -> int:
        """Moves as people count them (1. e4 e5 is one move)."""
        return (len(self.moves) + 1) // 2

    def last_clock(self, color: str) -> float | None:
        """Clock left for a colour after its final move. White plies are even indexes."""
        start = 0 if color == "white" else 1
        for clk in reversed(self.clocks[start::2]):
            if clk is not None:
                return clk
        return None

    def start_time_utc(self) -> datetime | None:
        date, time = self.headers.get("UTCDate"), self.headers.get("UTCTime")
        if not date or not time:
            return None
        return datetime.strptime(f"{date} {time}", "%Y.%m.%d %H:%M:%S").replace(tzinfo=timezone.utc)


def _clock_seconds(comment: str | None) -> float | None:
    if not comment:
        return None
    m = _CLOCK_RE.search(comment)
    if not m:
        return None
    h, mnt, s = m.groups()
    return int(h) * 3600 + int(mnt) * 60 + float(s)


def parse_pgn(pgn: str) -> ParsedPGN:
    headers = dict(_HEADER_RE.findall(pgn))

    # Movetext is everything after the header block.
    parts = pgn.split("\n\n", 1)
    movetext = parts[1] if len(parts) > 1 else ""

    moves, clocks = [], []
    for token in _TOKEN_RE.findall(movetext):
        if token.startswith("{"):
            # A comment belongs to the move just before it.
            if moves and clocks[-1] is None:
                clocks[-1] = _clock_seconds(token)
            continue
        san = _MOVE_NUMBER_RE.sub("", token)  # "1.e4" -> "e4", "1..." -> ""
        if not san or san in _RESULT_TOKENS or san.startswith("$"):  # "$1" = annotation glyph
            continue
        moves.append(san)
        clocks.append(None)

    return ParsedPGN(headers=headers, moves=moves, clocks=clocks)


def numbered_moves(moves: list[str]) -> str:
    """['e4', 'e5', 'Nf3'] -> '1. e4 e5 2. Nf3' (same format as openings.csv)."""
    out = []
    for i in range(0, len(moves), 2):
        out.append(f"{i // 2 + 1}. {' '.join(moves[i:i + 2])}")
    return " ".join(out)
