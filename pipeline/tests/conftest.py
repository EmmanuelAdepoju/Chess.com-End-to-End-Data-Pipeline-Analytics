import json
import sys
from pathlib import Path

import pytest

PIPELINE_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = PIPELINE_DIR.parent
sys.path.insert(0, str(PIPELINE_DIR))

SAMPLE = REPO_ROOT / "dev_files" / "Data" / "2024-01" / "games.json"


@pytest.fixture(scope="session")
def sample_games() -> list[dict]:
    return json.loads(SAMPLE.read_text())
