import math

import pytest

from app.analysis.classification import CATEGORIES, Evidence, classify
from app.analysis.scoring import Eval


def at(win):
    """Evaluation that gives White about this winning chance. Kept unrounded for boundary tests."""
    return Eval("cp", whiteCp=-math.log(100 / win - 1) / 0.00368208)


def mate(value):
    return Eval("mate", mateWhite=value)


def label(best=60, played=60, **kw):
    base = dict(white=True, legal_moves=30, played_is_top=False,
                best=at(best) if isinstance(best, (int, float)) else best, played=at(played) if isinstance(played, (int, float)) else played)
    return classify(Evidence(**{**base, **kw}))


@pytest.mark.parametrize("loss,expected", [(0, "excellent"), (1.99, "excellent"), (2.01, "good"), (4.99, "good"), (5.01, "inaccuracy"),
                                           (9.99, "inaccuracy"), (10.01, "mistake"), (19.99, "mistake"), (20.01, "blunder")])
def test_loss_boundaries(loss, expected):
    assert label(60, 60 - loss)[0] == expected


def test_black_mirrors_white():
    assert classify(Evidence(white=False, legal_moves=30, played_is_top=False, best=at(40), played=at(55)))[0] == "mistake"


def test_forced_and_pending():
    assert label(legal_moves=1, played_is_top=True) == ("best", ["FORCED_MOVE"], ["forced"])
    assert label(best=None, played=None)[0] is None
    assert label(stable=False, played_is_top=True)[:2] == (None, ["UNSTABLE_SEARCH"])


def test_book_gives_way_to_big_losses():
    assert label(60, 52, book=True)[0] == "book"
    assert label(60, 49, book=True)[0] == "mistake"
    assert label(50, mate(-4), book=True)[0] == "blunder"


SACRIFICE = dict(line=["a1a2"], san=["Ra2"], materialDelta=[-3, -3])


def test_brilliant_needs_every_condition():
    good = dict(best=70, played=69, sacrifice=SACRIFICE, confirmed=True, before=at(70))
    assert label(**good)[0] == "brilliant"
    assert label(**{**good, "confirmed": False})[0] == "excellent"
    assert label(**{**good, "sacrifice": None})[0] == "excellent"
    assert label(**{**good, "before": at(96)})[0] == "excellent"  # already overwhelming before the move
    assert label(**{**good, "before": None})[0] == "excellent"  # unknown is not "not overwhelming"
    # Section 5.4 puts the 95% cutoff on the position before the move, not on the best move's estimate.
    assert label(**{**good, "best": 96, "played": 96, "before": at(90)})[0] == "brilliant"
    assert label(**{**good, "best": 47, "played": 47})[0] == "excellent"
    assert label(**{**good, "played": 66})[0] == "good"


def test_great_needs_a_real_second_candidate():
    good = dict(best=60, played=60, played_is_top=True, second=at(44), confirmed=True)
    assert label(**good)[0] == "great"
    for change in (dict(second=None), dict(second=at(46)), dict(confirmed=False), dict(recapture=True)):
        assert label(**{**good, **change})[0] == "best"
    assert label(96, 96, played_is_top=True, second=at(80), confirmed=True)[0] == "best"


def test_miss_needs_the_opponents_mistake():
    assert label(80, 55, previous_loss=12)[0] == "miss"
    assert label(80, 55, previous_loss=9)[0] == "blunder"
    assert label(80, 55)[0] == "blunder"
    assert label(80, 62, previous_loss=12)[0] == "mistake"


def test_mate_transitions():
    assert label(mate(3), mate(6))[0] == "excellent"
    category, codes, flags = label(mate(3), 95)
    assert category != "blunder" and "MISSED_MATE" in codes and "mate" in flags
    assert label(mate(3), 50)[0] == "blunder"
    category, codes, _ = label(50, mate(-2))
    assert category == "blunder" and "ALLOWED_MATE" in codes
    assert label(mate(1), Eval("terminal", terminal="white_win"), played_is_top=True)[0] == "best"


def test_allowing_mate_is_severe_even_when_already_worse():
    """Spec 5.4: allowing forced mate from a non-losing position is a severe error; from a lost one, the loss decides."""
    assert label(45, mate(-5))[0] == "blunder"
    assert label(mate(-8), mate(-3))[0] == "excellent"


def test_every_label_is_known():
    assert len(CATEGORIES) == 10
    for best in range(5, 100, 5):
        for played in range(5, best + 1, 5):
            assert label(best, played)[0] in CATEGORIES
