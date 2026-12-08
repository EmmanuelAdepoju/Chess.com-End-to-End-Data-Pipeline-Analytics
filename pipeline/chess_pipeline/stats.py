"""Build the Wrapped payload (contracts/wrapped_stats.schema.json) from fact_games.

Each slide is either an object or null. Null means "not enough data, skip this
slide" - the frontend and video never have to guess. Thresholds live in
THRESHOLDS so design and code agree on when a slide appears.
"""

from datetime import datetime, timezone

import duckdb
import pyarrow as pa

from .transform import build_dim_openings, build_dim_results

CONTRACT_VERSION = "1.1.0"

THRESHOLDS = {
    "min_games_total": 10,            # below this, only intro + record are shown
    "rating_min_games": 10,           # per time class, to get a rating line
    "opening_min_games": 10,          # best/worst opening candidates
    "opening_color_min_games": 10,    # per family and colour, for openings_by_color
    "best_hour_min_games": 20,
    "tilt_min_pairs": 20,             # per side (after win / after loss)
    "tilt_session_gap_minutes": 15,   # next game within this = same session
    "giant_slayer_min_gap": 50,
    "rival_min_games": 3,
    "clutch_seconds": 5,
    "accuracy_min_reviewed": 10,
    "rating_series_max_points": 60,
    "best_month_min_months": 2,       # months with enough rated games in the hero time class
    "best_month_min_rated_games": 10, # per month, to count for best_month
    "best_month_win_rate_min_games": 20,
    "improved_opening_min_games": 8,  # per half of the year
    "improved_opening_min_gain": 0.05,
    "checkmate_min_mates": 5,
}

LIVE_CLASSES = ("bullet", "blitz", "rapid")
NIGHT_HOURS = (22, 23, 0, 1, 2, 3)
T = THRESHOLDS


def _rate(wins: int, losses: int, draws: int) -> dict:
    games = wins + losses + draws
    return {
        "games": games, "wins": wins, "losses": losses, "draws": draws,
        "win_rate": round(wins / games, 4) if games else None,
    }


def _iso(v) -> str | None:
    return v.isoformat() if v is not None else None


def _rows(con: duckdb.DuckDBPyConnection, sql: str, params=None) -> list[dict]:
    rel = con.sql(sql, params=params)
    cols = rel.columns
    return [dict(zip(cols, r)) for r in rel.fetchall()]


def _one(con, sql, params=None) -> dict | None:
    rows = _rows(con, sql, params)
    return rows[0] if rows else None


def _game_ref(r: dict) -> dict:
    return {
        "game_url": r["game_url"],
        "date": _iso(r["end_time_local"].date()),
        "time_class": r["time_class"],
        "color": r["color"],
        "opponent": r["opponent_username"],
        "rating": r["rating"],
        "opponent_rating": r["opponent_rating"],
        "final_fen": r["final_fen"],
    }


# ---------------------------------------------------------------- slides

def _intro(con) -> dict:
    r = _one(con, f"""
        SELECT count(*) AS games,
               coalesce(sum(duration_secs) FILTER (WHERE time_class IN {LIVE_CLASSES}), 0) AS secs,
               count(DISTINCT CAST(end_time_local AS DATE)) AS days_played
        FROM g""")
    busiest = _one(con, """
        SELECT CAST(end_time_local AS DATE) AS d, count(*) AS n
        FROM g GROUP BY 1 ORDER BY n DESC, d LIMIT 1""")
    return {
        "games_played": r["games"],
        "hours_played": round(r["secs"] / 3600, 1),
        "days_played": r["days_played"],
        "busiest_day": {"date": _iso(busiest["d"]), "games": busiest["n"]},
    }


def _formats(con) -> dict:
    rows = _rows(con, """
        SELECT time_class, count(*) AS games, count(*) / sum(count(*)) OVER () AS share
        FROM g GROUP BY 1 ORDER BY games DESC""")
    tc = _one(con, """
        SELECT time_control_label AS label, time_class, count(*) AS games
        FROM g GROUP BY 1, 2 ORDER BY games DESC LIMIT 1""")
    return {
        "by_time_class": [
            {"time_class": r["time_class"], "games": r["games"], "share": round(r["share"], 4)} for r in rows
        ],
        "favourite_time_class": rows[0]["time_class"],
        "favourite_time_control": tc,
    }


def _rating_journey(con) -> dict | None:
    classes = _rows(con, """
        SELECT time_class, count(*) AS games FROM g
        WHERE rated AND time_class IN ('bullet','blitz','rapid','daily')
        GROUP BY 1 HAVING count(*) >= $n ORDER BY games DESC""", {"n": T["rating_min_games"]})
    if not classes:
        return None
    out = []
    for c in classes:
        tcls = c["time_class"]
        s = _one(con, """
            SELECT arg_min(rating, end_time_utc) AS start_rating,
                   arg_max(rating, end_time_utc) AS end_rating,
                   max(rating) AS peak, min(rating) AS low
            FROM g WHERE rated AND time_class = $t""", {"t": tcls})
        peak_date = _one(con, """
            SELECT CAST(end_time_local AS DATE) AS d FROM g
            WHERE rated AND time_class = $t AND rating = $p ORDER BY end_time_utc LIMIT 1""",
            {"t": tcls, "p": s["peak"]})["d"]
        daily = _rows(con, """
            SELECT CAST(end_time_local AS DATE) AS d, arg_max(rating, end_time_utc) AS rating
            FROM g WHERE rated AND time_class = $t GROUP BY 1 ORDER BY 1""", {"t": tcls})
        step = max(1, -(-len(daily) // T["rating_series_max_points"]))
        series = daily[::step]
        if series[-1] is not daily[-1]:
            series.append(daily[-1])
        out.append({
            "time_class": tcls,
            "games": c["games"],
            "start_rating": s["start_rating"],
            "end_rating": s["end_rating"],
            "change": s["end_rating"] - s["start_rating"],
            "peak": {"rating": s["peak"], "date": _iso(peak_date)},
            "low": s["low"],
            "series": [{"date": _iso(p["d"]), "rating": p["rating"]} for p in series],
        })
    return {"main_time_class": out[0]["time_class"], "by_time_class": out}


def hero_time_class(rating_journey: dict) -> str:
    """The rating slide's hero: biggest absolute change; a tie keeps the class with more games."""
    return sorted(rating_journey["by_time_class"], key=lambda t: -abs(t["change"]))[0]["time_class"]


def _best_month(con, rating_journey: dict | None) -> dict | None:
    if rating_journey is None:
        return None
    hero = hero_time_class(rating_journey)
    months = _rows(con, """
        SELECT strftime(end_time_local, '%Y-%m') AS month, count(*) AS games,
               count(*) FILTER (WHERE outcome = 'win') AS w,
               arg_min(rating, end_time_utc) AS first_rating,
               arg_max(rating, end_time_utc) AS last_rating
        FROM g WHERE rated AND time_class = $t GROUP BY 1 ORDER BY 1""", {"t": hero})
    for i, m in enumerate(months):  # gain vs the last rating before this month
        m["rating_gain"] = m["last_rating"] - (months[i - 1]["last_rating"] if i else m["first_rating"])
    entry = lambda m: {  # noqa: E731
        "month": m["month"], "rating_gain": m["rating_gain"],
        "win_rate": round(m["w"] / m["games"], 4), "games": m["games"],
    }
    rated = [m for m in months if m["games"] >= T["best_month_min_rated_games"]]
    if len(rated) < T["best_month_min_months"]:
        return None
    # max() keeps the first of equals, and months are oldest first.
    by_rating = max(rated, key=lambda m: (m["rating_gain"], m["games"]))
    busy = [m for m in months if m["games"] >= T["best_month_win_rate_min_games"]]
    by_win_rate = max(busy, key=lambda m: (m["w"] / m["games"], m["games"])) if busy else None
    return {
        "time_class": hero,
        "by_rating": entry(by_rating),
        "by_win_rate": entry(by_win_rate) if by_win_rate else None,
    }


def _openings_with_top_line(where: str = "") -> str:
    """CTEs `f` (games with a known family, filtered by `where`) and `top` (each
    family's most played line). Ties go to the name first in A-Z: mode() picks
    any of the tied lines, and which one changes with DuckDB's thread count."""
    return f"""
        WITH f AS (SELECT * FROM g WHERE opening_family IS NOT NULL {where}),
        lines AS (SELECT opening_family, opening_name, count(*) AS n FROM f GROUP BY 1, 2),
        top AS (SELECT opening_family, first(opening_name ORDER BY n DESC, opening_name) AS top_line
                FROM lines GROUP BY 1)"""


def _most_improved_opening(con) -> dict | None:
    span = _one(con, "SELECT min(end_time_local) AS a, max(end_time_local) AS b FROM g")
    mid = span["a"] + (span["b"] - span["a"]) / 2  # middle of the player's year, not 1 July
    rows = _rows(con, _openings_with_top_line() + """
        SELECT opening_family AS family, any_value(top.top_line) AS top_line,
               count(*) FILTER (WHERE end_time_local <  $mid)                     AS g1,
               count(*) FILTER (WHERE end_time_local <  $mid AND outcome = 'win') AS w1,
               count(*) FILTER (WHERE end_time_local >= $mid)                     AS g2,
               count(*) FILTER (WHERE end_time_local >= $mid AND outcome = 'win') AS w2
        FROM f JOIN top USING (opening_family) GROUP BY 1""", {"mid": mid})
    n = T["improved_opening_min_games"]
    for r in rows:
        r["gain"] = r["w2"] / r["g2"] - r["w1"] / r["g1"] if r["g1"] and r["g2"] else None
    ok = [r for r in rows if r["g1"] >= n and r["g2"] >= n
          and round(r["gain"], 9) >= T["improved_opening_min_gain"]]  # round: 0.05 must not read as 0.0499..
    if not ok:
        return None
    best = min(ok, key=lambda r: (-r["gain"], -(r["g1"] + r["g2"]), r["family"]))
    return {
        "family": best["family"],
        "top_line": best["top_line"],
        "gain": round(best["gain"], 4),
        "split_date": _iso(mid.date()),
        "first_half": {"games": best["g1"], "win_rate": round(best["w1"] / best["g1"], 4)},
        "second_half": {"games": best["g2"], "win_rate": round(best["w2"] / best["g2"], 4)},
    }


def _progress(con, rating_journey: dict | None) -> dict | None:
    out = {"best_month": _best_month(con, rating_journey), "most_improved_opening": _most_improved_opening(con)}
    return out if any(out.values()) else None


def _record(con) -> dict:
    def rate(where: str) -> dict:
        r = _one(con, f"""
            SELECT count(*) FILTER (WHERE outcome = 'win')  AS w,
                   count(*) FILTER (WHERE outcome = 'loss') AS l,
                   count(*) FILTER (WHERE outcome = 'draw') AS d
            FROM g WHERE {where}""")
        return _rate(r["w"], r["l"], r["d"])
    return {"overall": rate("true"), "as_white": rate("color = 'white'"), "as_black": rate("color = 'black'")}


_OPENING_AGG = _openings_with_top_line("{where}") + """
    SELECT opening_family AS family, count(*) AS games,
           count(*) FILTER (WHERE outcome = 'win')  AS w,
           count(*) FILTER (WHERE outcome = 'loss') AS l,
           count(*) FILTER (WHERE outcome = 'draw') AS d,
           any_value(top.top_line) AS top_line
    FROM f JOIN top USING (opening_family)
    GROUP BY 1
"""


def _opening(r: dict) -> dict:
    return {"family": r["family"], "top_line": r["top_line"], **_rate(r["w"], r["l"], r["d"])}


def _signature_openings(con) -> dict | None:
    out = {}
    for color in ("white", "black"):
        r = _one(con, _OPENING_AGG.format(where=f"AND color = '{color}'") + " ORDER BY games DESC, family LIMIT 1")
        out[f"as_{color}"] = _opening(r) if r else None
    return out if any(out.values()) else None


def _best_and_worst_openings(con) -> dict | None:
    rows = _rows(con, _OPENING_AGG.format(where="") + " HAVING count(*) >= $n", {"n": T["opening_min_games"]})
    if len(rows) < 2:
        return None
    # Equal rates: best has more games, worst fewer; then A-Z, so ties can't flip between runs.
    best = min(rows, key=lambda r: (-r["w"] / r["games"], -r["games"], r["family"]))
    worst = min(rows, key=lambda r: (r["w"] / r["games"], r["games"], r["family"]))
    return {
        "min_games": T["opening_min_games"],
        "best": _opening(best),
        "worst": _opening(worst),
    }


def _openings_by_color(con) -> dict | None:
    def side(color: str) -> dict | None:
        rows = _rows(con, _OPENING_AGG.format(where=f"AND color = '{color}'") + " HAVING count(*) >= $n",
                     {"n": T["opening_color_min_games"]})
        k = min(3, len(rows) // 2)  # best and worst never share a family
        if k == 0:
            return None
        best = sorted(rows, key=lambda r: (-r["w"] / r["games"], -r["games"], r["family"]))[:k]
        taken = {r["family"] for r in best}
        worst = [r for r in sorted(rows, key=lambda r: (r["w"] / r["games"], -r["games"], r["family"]))
                 if r["family"] not in taken][:k]
        return {"best": [_opening(r) for r in best], "worst": [_opening(r) for r in worst]}

    out = {"white": side("white"), "black": side("black")}
    if not any(out.values()):
        return None
    return {"min_games": T["opening_color_min_games"], **out}


def _when_you_play(con) -> dict:
    by_hour = dict(_con_pairs(con, "SELECT hour(end_time_local), count(*) FROM g GROUP BY 1"))
    by_dow = dict(_con_pairs(con, "SELECT isodow(end_time_local), count(*) FROM g GROUP BY 1"))
    hours = [by_hour.get(h, 0) for h in range(24)]
    total = sum(hours)
    best = _one(con, """
        SELECT hour(end_time_local) AS hour, count(*) AS games,
               count(*) FILTER (WHERE outcome = 'win') / count(*) AS win_rate
        FROM g GROUP BY 1 HAVING count(*) >= $n ORDER BY win_rate DESC, games DESC LIMIT 1""",
        {"n": T["best_hour_min_games"]})
    return {
        "games_by_hour": hours,
        "games_by_weekday": [by_dow.get(d, 0) for d in range(1, 8)],  # Monday first
        "favourite_hour": max(range(24), key=lambda h: hours[h]),
        "favourite_weekday": max(range(1, 8), key=lambda d: by_dow.get(d, 0)),
        "night_owl_share": round(sum(hours[h] for h in NIGHT_HOURS) / total, 4),
        "best_hour": (
            {"hour": best["hour"], "games": best["games"], "win_rate": round(best["win_rate"], 4)} if best else None
        ),
    }


def _con_pairs(con, sql):
    return con.sql(sql).fetchall()


def _streaks(con) -> dict:
    def longest(outcome: str) -> dict | None:
        r = _one(con, """
            WITH s AS (
                SELECT *, row_number() OVER (ORDER BY end_time_utc)
                        - row_number() OVER (PARTITION BY outcome ORDER BY end_time_utc) AS grp
                FROM g)
            SELECT count(*) AS length,
                   CAST(min(end_time_local) AS DATE) AS start_date,
                   CAST(max(end_time_local) AS DATE) AS end_date
            FROM s WHERE outcome = $o GROUP BY grp ORDER BY length DESC, start_date LIMIT 1""",
            {"o": outcome})
        if not r:
            return None
        return {"length": r["length"], "start_date": _iso(r["start_date"]), "end_date": _iso(r["end_date"])}

    pairs = _one(con, f"""
        WITH s AS (
            SELECT outcome,
                   lag(outcome)      OVER (ORDER BY end_time_utc) AS prev_outcome,
                   lag(end_time_utc) OVER (ORDER BY end_time_utc) AS prev_end,
                   start_time_utc
            FROM g WHERE time_class IN {LIVE_CLASSES})
        SELECT count(*) FILTER (WHERE prev_outcome = 'win')                     AS after_win,
               count(*) FILTER (WHERE prev_outcome = 'win'  AND outcome = 'win') AS wins_after_win,
               count(*) FILTER (WHERE prev_outcome = 'loss')                    AS after_loss,
               count(*) FILTER (WHERE prev_outcome = 'loss' AND outcome = 'win') AS wins_after_loss
        FROM s
        WHERE start_time_utc - prev_end <= INTERVAL {T['tilt_session_gap_minutes']} MINUTE""")
    tilt = None
    if pairs["after_win"] >= T["tilt_min_pairs"] and pairs["after_loss"] >= T["tilt_min_pairs"]:
        aw = pairs["wins_after_win"] / pairs["after_win"]
        al = pairs["wins_after_loss"] / pairs["after_loss"]
        tilt = {
            "win_rate_after_win": round(aw, 4),
            "win_rate_after_loss": round(al, 4),
            "games_after_win": pairs["after_win"],
            "games_after_loss": pairs["after_loss"],
            "tilt_gap": round(aw - al, 4),  # positive = you play worse right after a loss
        }
    return {"longest_win_streak": longest("win"), "longest_loss_streak": longest("loss"), "tilt": tilt}


def _giant_slayer(con) -> dict | None:
    r = _one(con, """
        SELECT * FROM g WHERE outcome = 'win' AND opponent_rating - rating >= $n
        ORDER BY opponent_rating - rating DESC, end_time_utc LIMIT 1""", {"n": T["giant_slayer_min_gap"]})
    if not r:
        return None
    return {**_game_ref(r), "rating_gap": r["opponent_rating"] - r["rating"]}


def _rival(con) -> dict | None:
    r = _one(con, """
        SELECT opponent_username AS opponent, count(*) AS games,
               count(*) FILTER (WHERE outcome = 'win')  AS w,
               count(*) FILTER (WHERE outcome = 'loss') AS l,
               count(*) FILTER (WHERE outcome = 'draw') AS d
        FROM g GROUP BY 1 HAVING count(*) >= $n ORDER BY games DESC, opponent LIMIT 1""",
        {"n": T["rival_min_games"]})
    if not r:
        return None
    return {"opponent": r["opponent"], **_rate(r["w"], r["l"], r["d"])}


def _opponents(con) -> dict:
    r = _one(con, """
        WITH o AS (SELECT lower(opponent_username) AS opp, count(*) AS n FROM g GROUP BY 1)
        SELECT count(*) AS distinct_opponents,
               count(*) FILTER (WHERE n >= 2) AS repeat_opponents,
               coalesce(sum(n) FILTER (WHERE n = 1), 0) AS one_off_games,
               sum(n) AS games
        FROM o""")
    return {
        "distinct_opponents": r["distinct_opponents"],
        "repeat_opponents": r["repeat_opponents"],
        "one_off_share": round(r["one_off_games"] / r["games"], 4),
    }


PIECES = ("king", "queen", "rook", "bishop", "knight", "pawn")
_PIECE_LETTER = {"K": "king", "Q": "queen", "R": "rook", "B": "bishop", "N": "knight"}
_TOP_PIECE_ORDER = ("queen", "rook", "bishop", "knight", "pawn", "king")  # breaks ties


def mating_piece(san: str) -> str:
    """The piece that moved in a SAN move. Promotions count as pawn, castling as rook."""
    move = san.rstrip("+#!?")
    if move.startswith(("O-O", "0-0")):
        return "rook"
    return _PIECE_LETTER.get(move[:1], "pawn")


def _last_san(moves: str | None) -> str | None:
    """Last move of a numbered move string ("1. e4 e5 2. Qh5 ...")."""
    tokens = [t for t in (moves or "").split() if not t.rstrip(".").isdigit()]
    return tokens[-1] if tokens else None


def _checkmate_signature(con) -> dict | None:
    counts = dict.fromkeys(PIECES, 0)
    for (moves,) in con.sql("SELECT moves FROM g WHERE outcome = 'win' AND opponent_result_code = 'checkmated'").fetchall():
        san = _last_san(moves)
        if san:
            counts[mating_piece(san)] += 1
    total = sum(counts.values())
    if total < T["checkmate_min_mates"]:
        return None
    top = max(_TOP_PIECE_ORDER, key=lambda p: counts[p])  # max() keeps the first of equals
    return {"total": total, "top_piece": top, "by_piece": counts}


_HOW = {"checkmated": "checkmate", "resigned": "resignation", "timeout": "timeout", "abandoned": "abandonment"}


def _how_games_end(con) -> dict:
    def split(rows) -> dict:
        out = {"checkmate": 0, "resignation": 0, "timeout": 0, "abandonment": 0, "other": 0}
        for code, n in rows:
            out[_HOW.get(code, "other")] += n
        return out
    wins = con.sql("SELECT opponent_result_code, count(*) FROM g WHERE outcome = 'win' GROUP BY 1").fetchall()
    losses = con.sql("SELECT result_code, count(*) FROM g WHERE outcome = 'loss' GROUP BY 1").fetchall()
    draws = con.sql("SELECT result_code, count(*) FROM g WHERE outcome = 'draw' GROUP BY 1").fetchall()
    return {
        "wins_by": split(wins),
        "losses_by": split(losses),
        "draws_by": {code: n for code, n in sorted(draws)},
    }


def _clutch(con) -> dict:
    n = con.sql(f"""
        SELECT count(*) FROM g WHERE outcome = 'win' AND time_class IN {LIVE_CLASSES}
          AND clock_left_secs < {T['clutch_seconds']}""").fetchall()[0][0]
    closest = _one(con, f"""
        SELECT * FROM g WHERE outcome = 'win' AND time_class IN {LIVE_CLASSES} AND clock_left_secs IS NOT NULL
        ORDER BY clock_left_secs, end_time_utc LIMIT 1""")
    fastest = _one(con, """
        SELECT * FROM g WHERE outcome = 'win' AND opponent_result_code = 'checkmated'
        ORDER BY full_moves, end_time_utc LIMIT 1""")
    longest = _one(con, "SELECT * FROM g ORDER BY full_moves DESC, end_time_utc LIMIT 1")
    return {
        "clutch_seconds": T["clutch_seconds"],
        "clutch_wins": n,
        "closest_call": {**_game_ref(closest), "clock_left_secs": closest["clock_left_secs"]} if closest else None,
        "fastest_checkmate": {**_game_ref(fastest), "moves": fastest["full_moves"]} if fastest else None,
        "longest_game": {**_game_ref(longest), "moves": longest["full_moves"]} if longest else None,
    }


def _accuracy(con) -> dict | None:
    r = _one(con, "SELECT count(*) AS n, avg(accuracy) AS avg FROM g WHERE accuracy IS NOT NULL")
    if r["n"] < T["accuracy_min_reviewed"]:
        return None
    best = _one(con, "SELECT * FROM g WHERE accuracy IS NOT NULL ORDER BY accuracy DESC, end_time_utc LIMIT 1")
    return {
        "reviewed_games": r["n"],
        "average": round(r["avg"], 1),
        "best": {**_game_ref(best), "accuracy": round(best["accuracy"], 1)},
    }


# Persona: first rule that matches wins. Kept deliberately simple and explainable.
PERSONAS = [
    ("speed_demon", "The Speed Demon", "Bullet is your native language.",
     lambda s: s["formats"]["by_time_class"][0]["time_class"] == "bullet"
     and s["formats"]["by_time_class"][0]["share"] >= 0.5),
    ("night_owl", "The Night Owl", "Your best chess happens after dark.",
     lambda s: s["when_you_play"]["night_owl_share"] >= 0.4),
    ("specialist", "The Specialist", "One opening, mastered.",
     lambda s: s["_top_family_share"] >= 0.4),
    ("giant_slayer", "The Giant Slayer", "Higher-rated opponents don't scare you.",
     lambda s: s["_upset_share"] >= 0.15),
    ("grinder", "The Grinder", "You play every game to the very end.",
     lambda s: s["_avg_moves"] >= 45),
]
DEFAULT_PERSONA = ("all_rounder", "The All-Rounder", "A bit of everything, all year long.")


def _persona(con, s: dict) -> dict:
    extra = _one(con, """
        SELECT
          (SELECT max(c) FROM (SELECT count(*) AS c FROM g WHERE opening_family IS NOT NULL
                               GROUP BY opening_family)) / count(*)                       AS top_family_share,
          count(*) FILTER (WHERE outcome = 'win' AND opponent_rating - rating >= 100)
            / greatest(count(*) FILTER (WHERE outcome = 'win'), 1)                         AS upset_share,
          avg(full_moves)                                                                  AS avg_moves
        FROM g""")
    ctx = {**s, "_top_family_share": extra["top_family_share"] or 0,
           "_upset_share": extra["upset_share"], "_avg_moves": extra["avg_moves"]}
    traits = [key for key, _, _, rule in PERSONAS if rule(ctx)]
    key, title, tagline = next(((k, t, g) for k, t, g, rule in PERSONAS if rule(ctx)), DEFAULT_PERSONA)
    return {"key": key, "title": title, "tagline": tagline, "traits": traits}


# ---------------------------------------------------------------- entry point

def open_games(fact: pa.Table, year: int) -> duckdb.DuckDBPyConnection:
    """A connection with view `g`: the fact rows of one local year, joined to the dims."""
    con = duckdb.connect()
    con.register("fact", fact)
    con.register("dim_results", build_dim_results(con))
    con.register("dim_openings", build_dim_openings())
    con.execute(f"""
        CREATE TEMP VIEW g AS
        SELECT f.*, r.outcome, o.opening_name, o.opening_family, o.opening_variation
        FROM fact f
        JOIN dim_results r USING (result_code)
        LEFT JOIN dim_openings o USING (opening_id)
        WHERE year(f.end_time_local) = {int(year)}""")  # views can't take parameters
    return con


def build_wrapped(fact: pa.Table, username: str, year: int, tz: str) -> dict:
    """Wrapped payload for one user and year. `fact` is fact_games rows for that user."""
    con = open_games(fact, year)

    span = _one(con, "SELECT count(*) AS n, min(end_time_local) AS a, max(end_time_local) AS b FROM g")
    payload = {
        "contract_version": CONTRACT_VERSION,
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "player": {
            "username": username.lower(),
            "timezone": tz,
            "year": year,
            "first_game_date": _iso(span["a"].date()) if span["a"] else None,
            "last_game_date": _iso(span["b"].date()) if span["b"] else None,
        },
        "thresholds": THRESHOLDS,
        "slides": None,
    }
    if span["n"] == 0:
        return payload  # slides: null -> "no games this year" screen

    enough = span["n"] >= T["min_games_total"]
    slides = {
        "intro": _intro(con),
        "formats": _formats(con),
        "record": _record(con),
        "rating_journey": _rating_journey(con) if enough else None,
        "progress": None,  # needs rating_journey, filled below
        "signature_openings": _signature_openings(con) if enough else None,
        "best_and_worst_openings": _best_and_worst_openings(con) if enough else None,
        "openings_by_color": _openings_by_color(con) if enough else None,
        "when_you_play": _when_you_play(con) if enough else None,
        "streaks": _streaks(con) if enough else None,
        "opponents": _opponents(con) if enough else None,
        "giant_slayer": _giant_slayer(con) if enough else None,
        "rival": _rival(con) if enough else None,
        "how_games_end": _how_games_end(con) if enough else None,
        "checkmate_signature": _checkmate_signature(con) if enough else None,
        "clutch": _clutch(con) if enough else None,
        "accuracy": _accuracy(con) if enough else None,
    }
    slides["progress"] = _progress(con, slides["rating_journey"]) if enough else None
    slides["persona"] = _persona(con, slides) if enough else None
    payload["slides"] = slides
    return payload
