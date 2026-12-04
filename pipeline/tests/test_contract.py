import copy
import json
import re
import sys
from pathlib import Path

import jsonschema
import pytest

CONTRACTS = Path(__file__).resolve().parents[1] / "contracts"
sys.path.insert(0, str(CONTRACTS))

from make_examples import build_examples  # noqa: E402

SCHEMA = json.loads((CONTRACTS / "wrapped_stats.schema.json").read_text())
VALIDATOR = jsonschema.Draft202012Validator(SCHEMA, format_checker=jsonschema.FormatChecker())


@pytest.fixture(scope="module")
def built():
    return build_examples()


@pytest.mark.parametrize("name", ["full", "casual", "sparse", "no_games"])
def test_backend_output_matches_schema(built, name):
    errors = [f"{list(e.path)}: {e.message}" for e in VALIDATOR.iter_errors(built[name])]
    assert errors == []


@pytest.mark.parametrize("name", ["full", "casual", "sparse", "no_games"])
def test_committed_examples_are_up_to_date(built, name):
    committed = json.loads((CONTRACTS / "examples" / f"{name}.json").read_text())
    strip = lambda p: {k: v for k, v in p.items() if k != "generated_at"}  # noqa: E731
    assert strip(committed) == strip(json.loads(json.dumps(built[name]))), (
        "examples drifted from stats.py; run: python contracts/make_examples.py"
    )


def test_examples_cover_each_design_state(built):
    assert built["no_games"]["slides"] is None
    sparse = built["sparse"]["slides"]
    assert {k for k, v in sparse.items() if v is not None} == {"intro", "formats", "record"}
    casual = built["casual"]["slides"]
    assert any(v is None for v in casual.values()) and casual["persona"] is not None
    assert all(v is not None for v in built["full"]["slides"].values())


def test_schema_rejects_a_missing_slide(built):
    bad = copy.deepcopy(built["full"])
    del bad["slides"]["rival"]
    assert not VALIDATOR.is_valid(bad)


def test_schema_rejects_an_unknown_slide(built):
    bad = copy.deepcopy(built["full"])
    bad["slides"]["surprise"] = {}
    assert not VALIDATOR.is_valid(bad)


def test_typescript_lists_the_same_slides():
    ts = (CONTRACTS / "wrapped-stats.ts").read_text()
    block = re.search(r"export interface Slides \{(.*?)\n\}", ts, re.S).group(1)
    ts_slides = set(re.findall(r"^\s+(\w+):", block, re.M))
    assert ts_slides == set(SCHEMA["$defs"]["slides"]["required"])
