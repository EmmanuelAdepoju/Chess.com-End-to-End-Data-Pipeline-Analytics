from datetime import date

import pytest

from chess_pipeline.backfill import backfill_start


@pytest.mark.parametrize("signup, start", [
    (date(2026, 1, 1), date(2025, 1, 1)),
    (date(2026, 3, 31), date(2025, 1, 1)),
    (date(2026, 4, 1), date(2026, 1, 1)),
    (date(2026, 12, 6), date(2026, 1, 1)),
])
def test_backfill_start(signup, start):
    assert backfill_start(signup) == start
