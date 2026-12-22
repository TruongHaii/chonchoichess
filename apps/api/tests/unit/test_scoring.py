import math

import pytest

from app.analysis.scoring import ACCURACY_K, ACCURACY_POWER, Eval, accuracy_chance, accuracy_loss, aggregate, centipawn_loss, chance, chance_loss, move_accuracy, white_chance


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
    assert all(0 <= move_accuracy(x / 10) <= 100 for x in range(1001))
    values = [move_accuracy(x / 10) for x in range(1001)]
    assert values == sorted(values, reverse=True)  # a bigger drop never scores better


def test_accuracy_uses_its_own_fitted_conversion():
    # Accuracy is fitted to Chess.com's published game accuracies; the labels keep the shared winning chance.
    assert accuracy_chance(cp(0), True) == 50
    assert accuracy_chance(cp(100), True) == pytest.approx(100 / (1 + math.exp(-ACCURACY_K * 100)))
    assert accuracy_chance(cp(100), True) == pytest.approx(accuracy_chance(cp(-100), False))
    assert accuracy_loss(cp(10), cp(60), True) == 0 and accuracy_loss(None, cp(0), True) is None
    assert accuracy_loss(cp(0), mate(-2), True) == 50


def test_aggregate_is_a_power_mean():
    assert aggregate([100, 100]) == 100
    assert aggregate([100, 0]) == pytest.approx(100 * 0.5 ** (1 / ACCURACY_POWER))
    assert aggregate([80, 40]) < 60  # a bad move costs more than an average would show
    assert aggregate([None, 90]) == 90
    assert aggregate([None]) is None and aggregate([]) is None
