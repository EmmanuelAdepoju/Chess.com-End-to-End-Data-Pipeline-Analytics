"""Build the weekly report payload (contracts/weekly_report.schema.json) from fact_games.

    build_weekly(fact, "rhythmbear1", week_end=date(2026, 12, 4), tz="Africa/Lagos")

The week is the 7 local days ending on `week_end` (Saturday to Friday for the
Saturday email). `fact` should be the user's whole stored history: games
before the week give the rating baseline and the previous peak.
`summary` is null when there were no games, and then no email is sent.
"""

from datetime import date, datetime, timedelta, timezone

import duckdb
import pyarrow as pa

from .stats import _one, _rate, _rows
from .transform import build_dim_openings, build_dim_results

WEEKLY_CONTRACT_VERSION = "1.0.0"

WEEKLY_THRESHOLDS = {
    "opening_min_games": 3,        # best/worst opening of the week
    "peak_min_history_games": 20,  # games before the week, per time class, to call a new peak
    "rating_swing": 30,            # |change| in the main time class worth a headline
    "opening_leak_min_games": 5,
    "opening_leak_max_win_rate": 0.35,
    "streak_min": 5,
}
W = WEEKLY_THRESHOLDS
WEEKDAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]


def _week_view(con: duckdb.DuckDBPyConnection, fact: pa.Table, start: date, end: date) -> None:
    con.register("fact", fact)
    con.register("dim_results", build_dim_results(con))
    con.register("dim_openings", build_dim_openings())
    con.execute("""
        CREATE TEMP VIEW h AS
        SELECT f.*, r.outcome, o.opening_family
        FROM fact f
        JOIN dim_results r USING (result_code)
        LEFT JOIN dim_openings o USING (opening_id)""")
    # Views can't take parameters; the dates come from date objects, not user input.
    con.execute(f"""
        CREATE TEMP VIEW wk AS
        SELECT * FROM h WHERE CAST(end_time_local AS DATE) BETWEEN DATE '{start}' AND DATE '{end}'""")


def _by_time_class(con, start: date) -> list[dict]:
    rows = _rows(con, f"""
        WITH week AS (
            SELECT time_class, count(*) AS games,
                   count(*) FILTER (WHERE outcome = 'win')  AS w,
                   count(*) FILTER (WHERE outcome = 'loss') AS l,
                   count(*) FILTER (WHERE outcome = 'draw') AS d,
                   arg_min(rating, end_time_utc) AS first_rating,
                   arg_max(rating, end_time_utc) AS rating_end,
                   max(rating) AS week_peak
            FROM wk GROUP BY 1),
        before AS (
            SELECT time_class, arg_max(rating, end_time_utc) AS last_before, max(rating) AS peak_before,
                   count(*) AS games_before
            FROM h WHERE CAST(end_time_local AS DATE) < DATE '{start}' GROUP BY 1)
        SELECT week.*, before.last_before, before.peak_before, coalesce(before.games_before, 0) AS games_before
        FROM week LEFT JOIN before USING (time_class)
        ORDER BY games DESC, time_class""")
    out = []
    for r in rows:
        start_rating = r["last_before"] if r["last_before"] is not None else r["first_rating"]
        new_peak = (
            r["games_before"] >= W["peak_min_history_games"]
            and r["peak_before"] is not None
            and r["week_peak"] > r["peak_before"]
        )
        out.append({
            "time_class": r["time_class"],
            **_rate(r["w"], r["l"], r["d"]),
            "rating_start": start_rating,
            "rating_end": r["rating_end"],
            "change": r["rating_end"] - start_rating,
            "new_peak": r["week_peak"] if new_peak else None,
        })
    return out


def _openings(con) -> tuple[dict | None, dict | None, list[dict]]:
    rows = _rows(con, """
        SELECT opening_family AS family, count(*) AS games,
               count(*) FILTER (WHERE outcome = 'win')  AS w,
               count(*) FILTER (WHERE outcome = 'loss') AS l,
               count(*) FILTER (WHERE outcome = 'draw') AS d
        FROM wk WHERE opening_family IS NOT NULL GROUP BY 1""")
    fams = [{"family": r["family"], **_rate(r["w"], r["l"], r["d"])} for r in rows]
    eligible = [f for f in fams if f["games"] >= W["opening_min_games"]]
    if len(eligible) < 2:
        return None, None, fams
    best = max(eligible, key=lambda f: (f["win_rate"], f["games"]))
    worst = min(eligible, key=lambda f: (f["win_rate"], -f["games"]))
    if best["win_rate"] == worst["win_rate"]:
        return None, None, fams  # no spread worth showing
    return best, worst, fams


def _longest_win_streak(con) -> int:
    r = _one(con, """
        WITH s AS (
            SELECT outcome, row_number() OVER (ORDER BY end_time_utc)
                          - row_number() OVER (PARTITION BY outcome ORDER BY end_time_utc) AS grp
            FROM wk)
        SELECT coalesce(max(n), 0) AS n FROM (SELECT count(*) AS n FROM s WHERE outcome = 'win' GROUP BY grp)""")
    return r["n"]


def _insight(by_tc: list[dict], fams: list[dict], streak: int, busiest: dict) -> dict:
    peaks = [t for t in by_tc if t["new_peak"] is not None]
    if peaks:
        t = peaks[0]
        return {"key": "new_peak", "text": f"New {t['time_class']} peak: {t['new_peak']:,}."}
    main = by_tc[0]
    if abs(main["change"]) >= W["rating_swing"]:
        return {"key": "rating_swing", "text": f"Your {main['time_class']} rating moved {main['change']:+d} this week."}
    leaks = [f for f in fams
             if f["games"] >= W["opening_leak_min_games"] and f["win_rate"] <= W["opening_leak_max_win_rate"]]
    if leaks:
        f = max(leaks, key=lambda f: f["games"])
        wins = "1 win" if f["wins"] == 1 else f"{f['wins']} wins"
        return {"key": "opening_leak", "text": f"The {f['family']}: {wins} in {f['games']} games. Worth a look."}
    if streak >= W["streak_min"]:
        return {"key": "win_streak", "text": f"{streak} wins in a row, your best run of the week."}
    day = WEEKDAYS[date.fromisoformat(busiest["date"]).weekday()]
    games = "1 game" if busiest["games"] == 1 else f"{busiest['games']} games"
    return {"key": "busiest_day", "text": f"{day} was your busiest day: {games}."}


def build_weekly(fact: pa.Table, username: str, week_end: date, tz: str) -> dict:
    start = week_end - timedelta(days=6)
    payload = {
        "contract_version": WEEKLY_CONTRACT_VERSION,
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "player": {"username": username.lower(), "timezone": tz},
        "week": {"start": start.isoformat(), "end": week_end.isoformat()},
        "thresholds": WEEKLY_THRESHOLDS,
        "summary": None,
    }
    con = duckdb.connect()
    _week_view(con, fact, start, week_end)
    total = _one(con, """
        SELECT count(*) AS n,
               count(*) FILTER (WHERE outcome = 'win')  AS w,
               count(*) FILTER (WHERE outcome = 'loss') AS l,
               count(*) FILTER (WHERE outcome = 'draw') AS d
        FROM wk""")
    if total["n"] == 0:
        return payload

    busiest_row = _one(con, """
        SELECT CAST(end_time_local AS DATE) AS day, count(*) AS games
        FROM wk GROUP BY 1 ORDER BY games DESC, day LIMIT 1""")
    busiest = {"date": busiest_row["day"].isoformat(), "games": busiest_row["games"]}
    by_tc = _by_time_class(con, start)
    best, worst, fams = _openings(con)
    streak = _longest_win_streak(con)
    payload["summary"] = {
        **_rate(total["w"], total["l"], total["d"]),
        "by_time_class": by_tc,
        "best_opening": best,
        "worst_opening": worst,
        "longest_win_streak": streak,
        "busiest_day": busiest,
        "insight": _insight(by_tc, fams, streak, busiest),
    }
    return payload
