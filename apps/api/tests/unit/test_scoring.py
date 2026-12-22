import math

import pytest

from app.analysis.scoring import Eval, aggregate, centipawn_loss, chance, chance_loss, move_accuracy, weights, white_chance


def cp(value):
    return Eval("cp", whiteCp=value)


def mate(value):
    return Eval("mate", mateWhite=value)


def end(value):
    return Eval("terminal", terminal=value)


def test_win_chance_known_values():
    assert white_chance(cp(0)) == 50
    assert white_chance(cp(100)) == pytest.approx(100 / (1 + math.exp(-0.368208)))
    assert white_chance(cp(5000)) == white_chance(cp(1000)) < 100
    assert [white_chance(end(x)) for x in ("white_win", "draw", "black_win")] == [100, 50, 0]
    assert (white_chance(mate(3)), white_chance(mate(-3))) == (100, 0)
    assert white_chance(None) is None and white_chance(Eval("unavailable")) is None


@pytest.mark.parametrize("value", [-900, -120, 0, 35, 700])
def test_point_of_view_is_symmetric(value):
    assert chance(cp(value), True) == pytest.approx(chance(cp(-value), False))
    assert centipawn_loss(cp(value), cp(value - 80), True) == centipawn_loss(cp(-value), cp(80 - value), False) == 80


def test_losses_never_go_negative_or_mix_mate_with_cp():
    assert centipawn_loss(cp(10), cp(60), True) == 0
    assert chance_loss(cp(10), cp(60), True) == 0
    assert centipawn_loss(mate(2), cp(60), True) is None


def test_move_accuracy_bounds():
    assert move_accuracy(0) == 100 and move_accuracy(None) is None and move_accuracy(100) == 0
    assert move_accuracy(10) == pytest.approx(103.1668 * math.exp(-0.4354) - 3.1669)
    assert all(0 <= move_accuracy(x / 10) <= 100 for x in range(1001))


def test_weights_and_aggregate():
    assert weights([50, 50, 50]) == [.5, .5]
    assert weights([0, 100]) == [12]
    assert weights([50, None, None]) == [None, None]
    assert len(weights([50.0] * 79)) == 78
    assert aggregate([100, 50], [1, 1]) == pytest.approx((75 + 200 / 3) / 2)
    assert aggregate([100, 0], [1, 1]) == 25
    assert aggregate([None], [1]) is None and aggregate([], []) is None
