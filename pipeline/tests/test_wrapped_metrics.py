"""Contract 1.1.0 metrics: progress, opponents, checkmate_signature.

Real data where it can check a rule (2024-01 and 2024-01..04 for rhythmbear1),
synthetic rows for the threshold edges. Synthetic rows are real fact rows with
the fields under test overwritten, so every other column stays realistic.
"""

import sys
from collections import defaultdict
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pyarrow as pa
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "contracts"))

from chess_pipeline.stats import THRESHOLDS, build_wrapped, hero_time_class, mating_piece, _last_san  # noqa: E402
from chess_pipeline.transform import build_dim_openings  # noqa: E402
from make_examples import FULL_MONTHS, TZ, USER, month_fact  # noqa: E402

LAGOS = ZoneInfo(TZ)


@pytest.fixture(scope="module")
def january() -> pa.Table:
    return month_fact(1)


@pytest.fixture(scope="module")
def four_months() -> pa.Table:
    return pa.concat_tables([month_fact(m) for m in FULL_MONTHS])


@pytest.fixture(scope="module")
def family_ids() -> dict[str, str]:
    """An opening_id for each of two families."""
    rows = build_dim_openings().to_pylist()
    pick = lambda fam: next(r["opening_id"] for r in rows if r["opening_family"] == fam)  # noqa: E731
    return {"Sicilian": pick("Sicilian Defense"), "French": pick("French Defense")}


def make_fact(base: pa.Table, specs: list[dict]) -> pa.Table:
    """One row per spec: a real game with the spec's fields overwritten.

    Spec keys: at (local datetime), outcome (win/loss/draw), plus any fact column.
    """
    template = base.slice(0, 1).to_pylist()[0]
    code = {"win": "win", "loss": "resigned", "draw": "agreed"}
    rows = []
    for i, spec in enumerate(specs):
        spec = dict(spec)
        at = spec.pop("at")
        outcome = spec.pop("outcome", "loss")
        rows.append({
            **template,
            "game_url": f"https://www.chess.com/game/live/test{i}",
            "opponent_username": f"opp{i}",
            "time_class": "bullet",
            "rated": True,
            "opening_id": None,
            "result_code": code[outcome],
            "opponent_result_code": "resigned" if outcome == "win" else "win",
            "end_time_local": at,
            "end_time_utc": at.replace(tzinfo=LAGOS),
            "start_time_utc": (at - timedelta(minutes=3)).replace(tzinfo=LAGOS),
            **spec,
        })
    return pa.Table.from_pylist(rows, schema=base.schema)


def slides(fact: pa.Table, year: int = 2024) -> dict:
    return build_wrapped(fact, USER, year, TZ)["slides"]


def day(month: int, d: int, hour: int = 12) -> datetime:
    return datetime(2024, month, d, hour)


# ---------------------------------------------------------------- checkmate_signature

@pytest.mark.parametrize("san, piece", [
    ("Qxf7#", "queen"), ("Rd8#", "rook"), ("Bb5#", "bishop"), ("Nf7#", "knight"), ("Kf2#", "king"),
    ("e8=Q#", "pawn"), ("exd8=N#", "pawn"),   # promotions count as pawn
    ("O-O#", "rook"), ("O-O-O#", "rook"),     # castling counts as rook
    ("fxg7+", "pawn"), ("Qh4", "queen"),
])
def test_mating_piece(san, piece):
    assert mating_piece(san) == piece


def test_last_san_reads_numbered_moves():
    assert _last_san("1. e4 e5 2. Qh5 Nc6 3. Bc4 Nf6 4. Qxf7#") == "Qxf7#"
    assert _last_san("1. f3 e5 2. g4 Qh4#") == "Qh4#"  # Black mates
    assert _last_san("") is None and _last_san(None) is None


def test_checkmate_signature_on_january(january):
    sig = slides(january)["checkmate_signature"]
    assert sig == {
        "total": 84, "top_piece": "queen",
        "by_piece": {"king": 0, "queen": 59, "rook": 24, "bishop": 0, "knight": 0, "pawn": 1},
    }


def _mates(january, mating_moves: list[str], losses: int = 10) -> pa.Table:
    specs = [{"at": day(3, 1 + i), "outcome": "win", "opponent_result_code": "checkmated",
              "moves": f"1. e4 e5 2. Ke2 Ke7 3. {m}"} for i, m in enumerate(mating_moves)]
    specs += [{"at": day(4, 1 + i)} for i in range(losses)]
    return make_fact(january, specs)


def test_checkmate_signature_threshold(january):
    assert THRESHOLDS["checkmate_min_mates"] == 5
    assert slides(_mates(january, ["Qh7#"] * 4))["checkmate_signature"] is None
    assert slides(_mates(january, ["Qh7#"] * 5))["checkmate_signature"]["total"] == 5


def test_checkmate_signature_castling_and_promotion_through_the_pipeline(january):
    sig = slides(_mates(january, ["O-O#", "O-O-O#", "e8=Q#", "bxa1=N#", "Nf7#", "Kf2#"]))["checkmate_signature"]
    assert sig["by_piece"] == {"king": 1, "queen": 0, "rook": 2, "bishop": 0, "knight": 1, "pawn": 2}
    assert sig["top_piece"] == "rook"  # rook and pawn tie at 2: rook comes first


def test_checkmate_signature_only_counts_mates_the_player_delivered(january):
    # A loss by checkmate and a win on time are not checkmate wins.
    fact = _mates(january, ["Qh7#"] * 5)
    extra = make_fact(january, [
        {"at": day(5, 1), "outcome": "loss", "result_code": "checkmated", "moves": "1. f3 e5 2. g4 Qh4#"},
        {"at": day(5, 2), "outcome": "win", "opponent_result_code": "timeout", "moves": "1. e4 e5 2. Nf3"},
    ])
    assert slides(pa.concat_tables([fact, extra]))["checkmate_signature"]["total"] == 5


# ---------------------------------------------------------------- opponents

def test_opponents_compares_usernames_in_lowercase(january):
    names = ["Foo", "foo", "bar", "Bar", "BAR", "a", "b", "c", "d", "e"]
    fact = make_fact(january, [{"at": day(2, i + 1), "opponent_username": n} for i, n in enumerate(names)])
    assert slides(fact)["opponents"] == {"distinct_opponents": 7, "repeat_opponents": 2, "one_off_share": 0.5}


def test_opponents_threshold(january):
    n = THRESHOLDS["min_games_total"]
    assert slides(make_fact(january, [{"at": day(2, i + 1)} for i in range(n - 1)]))["opponents"] is None
    assert slides(make_fact(january, [{"at": day(2, i + 1)} for i in range(n)]))["opponents"] is not None


def test_opponents_on_january(january):
    assert slides(january)["opponents"] == {"distinct_opponents": 504, "repeat_opponents": 9, "one_off_share": 0.963}


# ---------------------------------------------------------------- progress.best_month

def month_games(month: int, ratings: list[int], wins: int = 0, start_day: int = 1, **extra) -> list[dict]:
    """Rated games on consecutive days of a month, the first `wins` of them won."""
    return [{"at": day(month, start_day + i), "rating": r, "outcome": "win" if i < wins else "loss", **extra}
            for i, r in enumerate(ratings)]


def test_best_month_needs_two_months_with_enough_rated_games(january):
    n = THRESHOLDS["best_month_min_rated_games"]
    one = make_fact(january, month_games(1, [1000] * n) + month_games(2, [1000] * (n - 1)))
    assert slides(one)["progress"] is None  # one qualifying month, and too few games for the opening part
    two = make_fact(january, month_games(1, [1000] * n) + month_games(2, [1000] * n))
    assert slides(two)["progress"]["best_month"] is not None


def test_best_month_first_month_gains_from_its_first_rating(january):
    jan = month_games(1, list(range(1000, 1010)))           # 1000 -> 1009: +9
    feb = month_games(2, [1012] * 9 + [1015])               # 1009 -> 1015: +6
    bm = slides(make_fact(january, jan + feb))["progress"]["best_month"]
    assert bm["by_rating"] == {"month": "2024-01", "rating_gain": 9, "win_rate": 0.0, "games": 10}


def test_best_month_gain_is_against_the_last_earlier_month_with_games(january):
    jan = month_games(1, [1100] * 10)                       # flat: +0
    mar = month_games(3, [1120] * 9 + [1150])               # February has no games: +50 vs January
    bm = slides(make_fact(january, jan + mar))["progress"]["best_month"]
    assert bm["by_rating"]["month"] == "2024-03" and bm["by_rating"]["rating_gain"] == 50
    # A thin month (too few games to be a candidate) is still the month before.
    feb = month_games(2, [1140] * 3)
    bm = slides(make_fact(january, jan + feb + mar))["progress"]["best_month"]
    assert bm["by_rating"]["month"] == "2024-03" and bm["by_rating"]["rating_gain"] == 10


def test_best_month_win_rate_needs_twenty_games(january):
    n = THRESHOLDS["best_month_win_rate_min_games"]
    jan = month_games(1, [1000] * (n - 1), wins=n - 1)      # 100% but only 19 games
    feb = month_games(2, [1000] * n, wins=n // 2)           # 50% over 20 games
    bm = slides(make_fact(january, jan + feb))["progress"]["best_month"]
    assert bm["by_win_rate"] == {"month": "2024-02", "rating_gain": 0, "win_rate": 0.5, "games": n}
    short = make_fact(january, month_games(1, [1000] * (n - 1)) + month_games(2, [1000] * (n - 1)))
    assert slides(short)["progress"]["best_month"]["by_win_rate"] is None


def test_best_month_follows_the_rating_slides_hero(january):
    # Bullet has more games, blitz the bigger change: blitz is the hero.
    bullet = month_games(1, [1000] * 15) + month_games(2, [1010] * 15)
    blitz = (month_games(1, [1500] * 10, start_day=16, time_class="blitz")
             + month_games(2, [1600] * 10, start_day=16, time_class="blitz"))
    s = slides(make_fact(january, bullet + blitz))
    assert hero_time_class(s["rating_journey"]) == "blitz"
    assert s["progress"]["best_month"]["time_class"] == "blitz"
    assert s["progress"]["best_month"]["by_rating"]["rating_gain"] == 100


def test_best_month_on_four_real_months(four_months):
    """Same answer as a plain-Python reading of the rule."""
    s = slides(four_months)
    hero = hero_time_class(s["rating_journey"])
    games = sorted((r for r in four_months.to_pylist()
                    if r["rated"] and r["time_class"] == hero and r["end_time_local"].year == 2024),
                   key=lambda r: r["end_time_utc"])
    by_month = defaultdict(list)
    for r in games:
        by_month[r["end_time_local"].strftime("%Y-%m")].append(r)
    months, prev_last = [], None
    for m in sorted(by_month):
        rows = by_month[m]
        base = rows[0]["rating"] if prev_last is None else prev_last
        wins = sum(r["result_code"] == "win" for r in rows)
        months.append({"month": m, "rating_gain": rows[-1]["rating"] - base,
                       "win_rate": round(wins / len(rows), 4), "games": len(rows), "_wr": wins / len(rows)})
        prev_last = rows[-1]["rating"]
    best_gain = max((m for m in months if m["games"] >= 10), key=lambda m: (m["rating_gain"], m["games"]))
    best_wr = max((m for m in months if m["games"] >= 20), key=lambda m: (m["_wr"], m["games"]))
    strip = lambda m: {k: v for k, v in m.items() if k != "_wr"}  # noqa: E731

    bm = s["progress"]["best_month"]
    assert len(months) == 4
    assert bm == {"time_class": hero, "by_rating": strip(best_gain), "by_win_rate": strip(best_wr)}


def test_best_month_is_null_on_one_month(january):
    assert slides(january)["progress"]["best_month"] is None


# ---------------------------------------------------------------- progress.most_improved_opening

def opening_games(fid: str, start: datetime, n: int, wins: int) -> list[dict]:
    return [{"at": start + timedelta(hours=i), "opening_id": fid, "outcome": "win" if i < wins else "loss"}
            for i in range(n)]


def test_most_improved_splits_at_the_midpoint_not_1_july(january, family_ids):
    # Active 1 March -> 31 May (noon to noon, 91 days): the midpoint is 16 April 00:00.
    # All of it is before 1 July, so a 1 July split would find no second half.
    span = [{"at": day(3, 1)}, {"at": day(5, 31)}]
    fid = family_ids["Sicilian"]
    fact = make_fact(january, span + opening_games(fid, day(4, 1), 8, 0) + opening_games(fid, day(5, 20), 8, 8))
    mio = slides(fact)["progress"]["most_improved_opening"]
    assert mio["family"] == "Sicilian Defense"
    assert mio["split_date"] == "2024-04-16"
    assert mio["first_half"] == {"games": 8, "win_rate": 0.0}
    assert mio["second_half"] == {"games": 8, "win_rate": 1.0}
    assert mio["gain"] == 1.0


def test_most_improved_needs_enough_games_in_each_half(january, family_ids):
    n = THRESHOLDS["improved_opening_min_games"]
    span = [{"at": day(3, 1)}, {"at": day(5, 31)}]
    fid = family_ids["Sicilian"]
    short = make_fact(january, span + opening_games(fid, day(4, 1), n - 1, 0) + opening_games(fid, day(5, 20), n, n))
    assert slides(short)["progress"] is None  # both parts null
    ok = make_fact(january, span + opening_games(fid, day(4, 1), n, 0) + opening_games(fid, day(5, 20), n, n))
    assert slides(ok)["progress"]["most_improved_opening"] is not None


@pytest.mark.parametrize("n, w1, w2, qualifies", [
    (25, 10, 11, False),  # 0.40 -> 0.44: +4 points
    (20, 5, 6, True),     # 0.25 -> 0.30: +5 points (0.3 - 0.25 is 0.0499... in floats)
    (20, 7, 8, True),     # 0.35 -> 0.40
])
def test_most_improved_needs_a_five_point_gain(january, family_ids, n, w1, w2, qualifies):
    assert THRESHOLDS["improved_opening_min_gain"] == 0.05
    span = [{"at": day(3, 1)}, {"at": day(5, 31)}]
    fid = family_ids["French"]
    fact = make_fact(january, span + opening_games(fid, day(3, 2), n, w1) + opening_games(fid, day(5, 1), n, w2))
    mio = (slides(fact)["progress"] or {}).get("most_improved_opening")
    assert (mio is not None) == qualifies
    if qualifies:
        assert mio["gain"] == 0.05


def test_most_improved_picks_the_biggest_gain(january, family_ids):
    span = [{"at": day(3, 1)}, {"at": day(5, 31)}]
    fact = make_fact(january, span
                     + opening_games(family_ids["Sicilian"], day(3, 2), 10, 2) + opening_games(family_ids["Sicilian"], day(5, 1), 10, 6)
                     + opening_games(family_ids["French"], day(3, 10), 10, 2) + opening_games(family_ids["French"], day(5, 10), 10, 9))
    assert slides(fact)["progress"]["most_improved_opening"]["family"] == "French Defense"


def test_most_improved_on_four_real_months(four_months):
    mio = slides(four_months)["progress"]["most_improved_opening"]
    assert mio["first_half"]["games"] >= 8 and mio["second_half"]["games"] >= 8
    assert mio["gain"] >= 0.05
    assert mio["top_line"].startswith(mio["family"])


# ---------------------------------------------------------------- progress itself

def test_progress_is_null_only_when_both_parts_are(january):
    p = slides(january)["progress"]  # one month: no best_month, but an improved opening
    assert p["best_month"] is None and p["most_improved_opening"] is not None
    casual = slides(january.take(list(range(0, january.num_rows, 8))))
    assert casual["progress"] is None


# ---------------------------------------------------------------- openings_by_color

@pytest.fixture(scope="module")
def eight_families() -> list[tuple[str, str]]:
    """(opening_id, family) for eight different families."""
    seen: dict[str, str] = {}
    for r in build_dim_openings().to_pylist():
        seen.setdefault(r["opening_family"], r["opening_id"])
        if len(seen) == 8:
            break
    return [(fid, fam) for fam, fid in seen.items()]


def family_games(fid: str, color: str, n: int, wins: int, month: int) -> list[dict]:
    return [{"at": day(month, 1 + i), "opening_id": fid, "color": color, "outcome": "win" if i < wins else "loss"}
            for i in range(n)]


@pytest.mark.parametrize("families, k", [(1, None), (2, 1), (5, 2), (6, 3), (8, 3)])
def test_openings_by_color_list_sizes_never_overlap(january, eight_families, families, k):
    specs = []
    for i, (fid, _) in enumerate(eight_families[:families]):
        specs += family_games(fid, "white", 10, i + 1, month=1 + i)  # win rates 0.1, 0.2, ...
    o = slides(make_fact(january, specs))["openings_by_color"]
    if k is None:
        assert o is None  # one family, and nothing as Black: the whole slide is null
        return
    white = o["white"]
    assert len(white["best"]) == len(white["worst"]) == k
    assert not {x["family"] for x in white["best"]} & {x["family"] for x in white["worst"]}
    assert [x["win_rate"] for x in white["best"]] == sorted((x["win_rate"] for x in white["best"]), reverse=True)
    assert [x["win_rate"] for x in white["worst"]] == sorted(x["win_rate"] for x in white["worst"])
    assert white["best"][0]["win_rate"] == families / 10 and white["worst"][0]["win_rate"] == 0.1
    assert o["black"] is None


def test_openings_by_color_keeps_colours_apart(january, eight_families):
    (a, fam_a), (b, fam_b), (c, fam_c) = eight_families[:3]
    specs = family_games(a, "white", 10, 8, 1) + family_games(b, "white", 10, 2, 2) + family_games(c, "black", 10, 5, 3)
    o = slides(make_fact(january, specs))["openings_by_color"]
    assert [x["family"] for x in o["white"]["best"]] == [fam_a]
    assert [x["family"] for x in o["white"]["worst"]] == [fam_b]
    assert o["black"] is None  # one family as Black is not enough


def test_openings_by_color_threshold(january, eight_families):
    n = THRESHOLDS["opening_color_min_games"]
    (a, _), (b, _) = eight_families[:2]
    short = family_games(a, "black", n, 5, 1) + family_games(b, "black", n - 1, 5, 2)
    assert slides(make_fact(january, short))["openings_by_color"] is None
    ok = family_games(a, "black", n, 5, 1) + family_games(b, "black", n, 5, 2)
    o = slides(make_fact(january, ok))["openings_by_color"]
    # Same win rate: best is decided by games, then name; worst never repeats it.
    assert len(o["black"]["best"]) == len(o["black"]["worst"]) == 1
    assert o["black"]["best"][0]["family"] != o["black"]["worst"][0]["family"]


def test_openings_by_color_on_four_real_months(four_months):
    o = slides(four_months)["openings_by_color"]
    for color in ("white", "black"):
        side = o[color]
        assert len(side["best"]) == len(side["worst"]) == 3
        assert min(x["win_rate"] for x in side["best"]) >= max(x["win_rate"] for x in side["worst"])
        assert all(x["games"] >= o["min_games"] for x in side["best"] + side["worst"])


# ---------------------------------------------------------------- deterministic ties

def test_top_line_ties_go_to_the_first_name(january):
    """Two lines of one family, two games each: the top line is the first in A-Z.
    (mode() returned either one, depending on DuckDB's thread count.)"""
    rows = build_dim_openings().to_pylist()
    by_family = defaultdict(list)
    for r in rows:
        by_family[r["opening_family"]].append(r)
    lines = sorted(by_family["English Opening"], key=lambda r: r["opening_name"])[:2]
    specs = [{"at": day(2, 1 + i), "opening_id": lines[i % 2]["opening_id"], "color": "black"} for i in range(4)]
    specs += [{"at": day(3, 1 + i)} for i in range(6)]
    sig = slides(make_fact(january, specs))["signature_openings"]["as_black"]
    assert sig["top_line"] == lines[0]["opening_name"]


@pytest.mark.parametrize("threads", [1, 4, 8])
def test_openings_are_the_same_at_any_thread_count(four_months, threads):
    """The real Jan-Apr data has three English lines tied as Black."""
    from chess_pipeline.stats import _openings_by_color, open_games  # noqa: PLC0415
    results = set()
    for _ in range(10):
        con = open_games(four_months, 2024)
        con.execute(f"SET threads = {threads}")
        results.add(repr(_openings_by_color(con)))
    assert len(results) == 1
    english = next(o for o in _openings_by_color(con)["black"]["worst"] if o["family"] == "English Opening")
    assert english["top_line"] == "English Opening: Agincourt Defense"
