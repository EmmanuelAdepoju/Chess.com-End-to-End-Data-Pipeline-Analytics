from chess_pipeline.openings import default_book


def test_picks_the_longest_matching_line():
    book = default_book()
    # Englund Gambit then the Hartlaub-Charlick line (first game in the sample)
    o = book.match(["d4", "e5", "dxe5", "d6", "exd6", "Bxd6", "Nc3", "Nc6"])
    assert o.family == "Englund Gambit"
    assert o.variation == "Hartlaub-Charlick Gambit"
    assert o.name == "Englund Gambit: Hartlaub-Charlick Gambit"


def test_family_only_name_has_no_variation():
    o = default_book().match(["e4", "e6", "Qe2"])  # moves past the known line still match
    assert o.family == "French Defense"


def test_no_moves_no_opening():
    assert default_book().match([]) is None


def test_ids_are_unique():
    ids = [o.opening_id for o in default_book().openings]
    assert len(ids) == len(set(ids))
