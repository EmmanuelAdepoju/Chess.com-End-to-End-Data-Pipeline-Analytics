import json
import sys
from datetime import date
from pathlib import Path

import duckdb
import jsonschema
import pytest

from chess_pipeline import build_fact_games
from chess_pipeline.weekly import _insight, build_weekly

CONTRACTS = Path(__file__).resolve().parents[1] / "contracts"
sys.path.insert(0, str(CONTRACTS))

from make_examples import SAMPLE, TZ, USER, WEEKLY_CASES, build_weekly_examples  # noqa: E402

SCHEMA = json.loads((CONTRACTS / "weekly_report.schema.json").read_text())
VALIDATOR = jsonschema.Draft202012Validator(SCHEMA, format_checker=jsonschema.FormatChecker())


@pytest.fixture(scope="module")
def built():
    return build_weekly_examples()


@pytest.fixture(scope="module")
def fact():
    return build_fact_games(json.loads(SAMPLE.read_text()), USER, TZ, 2024, 1)


@pytest.mark.parametrize("name", list(WEEKLY_CASES))
def test_output_matches_schema(built, name):
    errors = [f"{list(e.path)}: {e.message}" for e in VALIDATOR.iter_errors(built[name])]
    assert errors == []


@pytest.mark.parametrize("name", list(WEEKLY_CASES))
def test_committed_examples_are_up_to_date(built, name):
    committed = json.loads((CONTRACTS / "examples" / "weekly" / f"{name}.json").read_text())
    strip = lambda p: {k: v for k, v in p.items() if k != "generated_at"}  # noqa: E731
    assert strip(committed) == strip(json.loads(json.dumps(built[name]))), (
        "examples drifted from weekly.py; run: python contracts/make_examples.py"
    )


@pytest.mark.parametrize("name", [n for n in WEEKLY_CASES if n not in ("quiet", "no_games")])
def test_each_example_shows_its_insight(built, name):
    assert built[name]["summary"]["insight"]["key"] == name


def test_no_games_means_no_summary(built):
    assert built["no_games"]["summary"] is None
    assert built["no_games"]["week"] == {"start": "2024-02-24", "end": "2024-03-01"}


def test_schema_rejects_an_unknown_insight(built):
    bad = json.loads(json.dumps(built["new_peak"]))
    bad["summary"]["insight"]["key"] = "surprise"
    assert not VALIDATOR.is_valid(bad)


def test_week_is_seven_local_days(fact, built):
    week = built["new_peak"]["week"]
    expected = duckdb.sql(
        "SELECT count(*) FROM fact WHERE CAST(end_time_local AS DATE) BETWEEN $s AND $e",
        params={"s": date.fromisoformat(week["start"]), "e": date.fromisoformat(week["end"])},
    ).to_arrow_table().column(0)[0].as_py()
    assert built["new_peak"]["summary"]["games"] == expected
    assert (date.fromisoformat(week["end"]) - date.fromisoformat(week["start"])).days == 6


def test_rating_start_is_the_last_rating_before_the_week(fact, built):
    bullet = next(t for t in built["new_peak"]["summary"]["by_time_class"] if t["time_class"] == "bullet")
    last_before = duckdb.sql(
        """SELECT arg_max(rating, end_time_utc) FROM fact
           WHERE time_class = 'bullet' AND CAST(end_time_local AS DATE) < DATE '2024-01-20'"""
    ).to_arrow_table().column(0)[0].as_py()
    assert bullet["rating_start"] == last_before
    assert bullet["change"] == bullet["rating_end"] - bullet["rating_start"]


def test_no_new_peak_without_enough_history(fact):
    # Only the week itself: nothing earlier to beat, so no "new peak" claim.
    week_only = duckdb.sql(
        "SELECT * FROM fact WHERE CAST(end_time_local AS DATE) BETWEEN DATE '2024-01-20' AND DATE '2024-01-26'"
    ).to_arrow_table()
    s = build_weekly(week_only, USER, date(2024, 1, 26), TZ)["summary"]
    assert all(t["new_peak"] is None for t in s["by_time_class"])
    assert s["insight"]["key"] != "new_peak"


def _tc(change, peak=None):
    return {"time_class": "blitz", "games": 10, "wins": 5, "losses": 5, "draws": 0, "win_rate": 0.5,
            "rating_start": 1000, "rating_end": 1000 + change, "change": change, "new_peak": peak}


def _fam(name, wins, games):
    return {"family": name, "games": games, "wins": wins, "losses": games - wins, "draws": 0,
            "win_rate": round(wins / games, 4)}


BUSY = {"date": "2024-01-17", "games": 9}


def test_insight_opening_leak():
    i = _insight([_tc(5)], [_fam("French Defense", 1, 6), _fam("Italian Game", 4, 6)], 2, BUSY)
    assert i == {"key": "opening_leak", "text": "The French Defense: 1 win in 6 games. Worth a look."}


def test_insight_order_peak_then_swing_then_fallback():
    assert _insight([_tc(-40, peak=1100)], [], 0, BUSY)["key"] == "new_peak"
    assert _insight([_tc(-40)], [], 9, BUSY)["text"] == "Your blitz rating moved -40 this week."
    assert _insight([_tc(5)], [], 4, BUSY)["text"] == "Wednesday was your busiest day: 9 games."
