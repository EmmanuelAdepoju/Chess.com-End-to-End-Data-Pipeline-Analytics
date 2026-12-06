"""Subscriber backfill rules (shared by the API and the weekly job)."""

from datetime import date


def backfill_start(signup: date) -> date:
    """First day of history to load for a new subscriber.

    From 1 January of the signup year, or of the year before when signing up
    in January-March, so there are always at least ~3 months of games.
    Caps a signup at ~15 archive calls.
    """
    return date(signup.year - 1 if signup.month <= 3 else signup.year, 1, 1)
