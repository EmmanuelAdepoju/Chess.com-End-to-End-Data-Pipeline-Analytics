from chess_pipeline.pgn import numbered_moves, parse_pgn

PGN_WITH_CLOCKS = """[Event "Live Chess"]
[UTCDate "2024.01.01"]
[UTCTime "18:37:11"]
[ECO "C00"]

1. e4 {[%clk 0:02:01]} 1... e6 {[%clk 0:01:55.5]} 2. Nf3 {[%clk 0:02:00]} 1-0
"""

PGN_NO_CLOCKS = """[Event "Daily"]

1. d4 d5 2. c4 e6 3. Nc3 1/2-1/2
"""


def test_moves_and_clocks():
    p = parse_pgn(PGN_WITH_CLOCKS)
    assert p.moves == ["e4", "e6", "Nf3"]
    assert p.full_moves == 2
    assert p.last_clock("white") == 120.0
    assert p.last_clock("black") == 115.5
    assert p.headers["ECO"] == "C00"
    assert p.start_time_utc().isoformat() == "2024-01-01T18:37:11+00:00"


def test_no_clocks_still_parses_moves():
    p = parse_pgn(PGN_NO_CLOCKS)
    assert p.moves == ["d4", "d5", "c4", "e6", "Nc3"]
    assert p.last_clock("white") is None
    assert p.start_time_utc() is None


def test_numbered_moves_matches_csv_format():
    assert numbered_moves(["e4", "e5", "Nf3"]) == "1. e4 e5 2. Nf3"
