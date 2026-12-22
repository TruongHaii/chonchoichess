"""Scoring v1: pure functions, no engine. See docs/analysis/scoring.md for the definitions."""
from __future__ import annotations

from dataclasses import asdict, dataclass
import math
from statistics import fmean

VERSION = "scoring_v2"
ACCURACY_ALGORITHM = "fitted_v1"
CP_CLAMP = 1000
# Accuracy is fitted to Chess.com's published game accuracies (docs/analysis/accuracy-fit.md): its own winning-chance
# slope, a per-move curve over the drop in that chance (percentage points), and a power mean over the game.
ACCURACY_K = 0.0030656
ACCURACY_CURVE = ((0, 100.0), (1, 99.06), (2, 96.46), (3.5, 80.67), (5, 58.85), (7.5, 45.7), (10, 17.62), (15, 4.17), (20, 0.0))
ACCURACY_POWER = 0.4711


@dataclass(frozen=True)
class Eval:
    """One evaluation, always from White's point of view. Unavailable values stay None."""
    kind: str  # cp | mate | terminal | unavailable
    whiteCp: int | None = None
    mateWhite: int | None = None
    terminal: str | None = None  # white_win | black_win | draw
    depth: int | None = None
    nodes: int | None = None
    bound: str = "exact-or-unspecified"
    source: str = "stockfish"
    reason: str | None = None
    wdl: list[int] | None = None  # wins, draws, losses per mille from White's point of view; older reviews have none

    def dict(self) -> dict:
        return asdict(self)


def white_chance(value: Eval | None) -> float | None:
    """Estimated winning chance for White, 0 to 100. A model estimate, not measured odds."""
    if value is None or value.kind == "unavailable":
        return None
    if value.kind == "terminal":
        return {"white_win": 100.0, "draw": 50.0, "black_win": 0.0}[value.terminal]
    if value.kind == "mate":
        return 100.0 if value.mateWhite > 0 else 0.0
    cp = max(-CP_CLAMP, min(CP_CLAMP, value.whiteCp))
    return 100 / (1 + math.exp(-0.00368208 * cp))


def chance(value: Eval | None, white: bool) -> float | None:
    """Winning chance for the given side."""
    result = white_chance(value)
    return None if result is None else result if white else 100 - result


def centipawn_loss(best: Eval | None, played: Eval | None, white: bool) -> int | None:
    """Only cp against cp. Mate transitions are tracked by reason codes instead."""
    if best is None or played is None or best.kind != "cp" or played.kind != "cp":
        return None
    return max(0, (1 if white else -1) * (best.whiteCp - played.whiteCp))


def chance_loss(before: Eval | None, after: Eval | None, white: bool) -> float | None:
    a, b = chance(before, white), chance(after, white)
    return None if a is None or b is None else max(0.0, a - b)


def accuracy_chance(value: Eval | None, white: bool) -> float | None:
    """The winning chance used for accuracy only: same ends as chance(), the fitted slope in between."""
    if value is None or value.kind != "cp":
        return chance(value, white)
    cp = max(-CP_CLAMP, min(CP_CLAMP, value.whiteCp)) * (1 if white else -1)
    return 100 / (1 + math.exp(-ACCURACY_K * cp))


def accuracy_loss(before: Eval | None, after: Eval | None, white: bool) -> float | None:
    a, b = accuracy_chance(before, white), accuracy_chance(after, white)
    return None if a is None or b is None else max(0.0, a - b)


def move_accuracy(loss: float | None) -> float | None:
    """Straight lines between the fitted points; past the last point a move scores 0."""
    if loss is None:
        return None
    if loss <= 0:
        return 100.0
    for (x0, y0), (x1, y1) in zip(ACCURACY_CURVE, ACCURACY_CURVE[1:]):
        if loss <= x1:
            return y0 + (y1 - y0) * (loss - x0) / (x1 - x0)
    return ACCURACY_CURVE[-1][1]


def aggregate(accuracies: list[float | None]) -> float | None:
    """Power mean of the scored moves. No valid move gives None."""
    rows = [a for a in accuracies if a is not None]
    if not rows:
        return None
    return fmean(a ** ACCURACY_POWER for a in rows) ** (1 / ACCURACY_POWER)


def mean(values: list[float | None]) -> float | None:
    valid = [v for v in values if v is not None]
    return fmean(valid) if valid else None
