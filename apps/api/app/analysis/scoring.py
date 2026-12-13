"""Scoring v1: pure functions, no engine. See docs/analysis/scoring.md for the definitions."""
from __future__ import annotations

from dataclasses import asdict, dataclass
import math
from statistics import fmean, pstdev

VERSION = "scoring_v1"
ACCURACY_ALGORITHM = "public_formula_v1"
CP_CLAMP = 1000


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


def move_accuracy(loss: float | None) -> float | None:
    if loss is None:
        return None
    if loss <= 0:
        return 100.0
    return max(0.0, min(100.0, 103.1668 * math.exp(-0.04354 * loss) - 3.1669))


def weights(chances: list[float | None]) -> list[float | None]:
    """Volatility weight per ply from a centered window over its before/after positions."""
    plies = len(chances) - 1
    size = max(2, min(8, plies // 10))
    result: list[float | None] = []
    for ply in range(plies):
        extra = max(0, size - 2)
        low, high = ply - (extra + 1) // 2, ply + 2 + extra // 2
        window = [c for c in chances[max(0, low):high] if c is not None]
        result.append(None if len(window) < 2 else max(0.5, min(12.0, pstdev(window))))
    return result


def aggregate(accuracies: list[float | None], weight: list[float | None]) -> float | None:
    """Mean of the weighted mean and the harmonic mean. No valid move gives None."""
    rows = [(a, w) for a, w in zip(accuracies, weight) if a is not None and w is not None]
    if not rows:
        return None
    weighted = sum(a * w for a, w in rows) / sum(w for _, w in rows)
    harmonic = 0.0 if any(a <= 0 for a, _ in rows) else len(rows) / sum(1 / a for a, _ in rows)
    return (weighted + harmonic) / 2


def mean(values: list[float | None]) -> float | None:
    valid = [v for v in values if v is not None]
    return fmean(valid) if valid else None
