"""classifier_v1: one label per ply, decided from stored evidence only."""
from __future__ import annotations

from dataclasses import dataclass, field

from .scoring import Eval, chance

VERSION = "classifier_v1"
CATEGORIES = ("brilliant", "great", "best", "excellent", "good", "book", "inaccuracy", "mistake", "miss", "blunder")
NEAR_BEST, GOOD, INACCURACY, MISTAKE, BLUNDER = 2.0, 2.0, 5.0, 10.0, 20.0


@dataclass
class Evidence:
    white: bool
    legal_moves: int
    played_is_top: bool
    best: Eval | None = None
    played: Eval | None = None
    second: Eval | None = None           # genuine second candidate, None when not searched
    book: bool = False
    stable: bool = True                  # root scores are consistent
    confirmed: bool = False              # repeated at a higher common budget
    recapture: bool = False
    sacrifice: dict | None = None        # verified acceptance line, see sacrifice.py
    previous_loss: float | None = None   # opponent's root winning-chance loss one ply earlier
    before: Eval | None = None           # the position before the move, for "not already overwhelming"
    flags: list[str] = field(default_factory=list)


def classify(e: Evidence) -> tuple[str | None, list[str], list[str]]:
    """(category, reason codes, flags). None means pending: never counted as a grade."""
    flags = list(e.flags)
    best, played = chance(e.best, e.white), chance(e.played, e.white)
    if best is None or played is None:
        if e.legal_moves == 1:
            return "best", ["FORCED_MOVE"], [*flags, "forced"]
        return None, ["EVALUATION_UNAVAILABLE"], flags
    loss = max(0.0, best - played)
    sign = 1 if e.white else -1
    had_mate = e.best.kind == "mate" and e.best.mateWhite * sign > 0
    mates = e.played.kind == "mate" and e.played.mateWhite * sign > 0 or e.played.kind == "terminal" and played == 100
    gets_mated = e.played.kind == "mate" and e.played.mateWhite * sign < 0
    was_mated = e.best.kind == "mate" and e.best.mateWhite * sign < 0
    codes: list[str] = []
    if had_mate and not mates:
        codes.append("MISSED_MATE")
    if gets_mated and not was_mated:
        codes.append("ALLOWED_MATE")
    if mates or gets_mated or had_mate:
        flags.append("mate")
    if e.sacrifice:
        flags.append("sacrifice")
    if not e.stable:
        flags.append("unstable")
    if e.book:
        flags.append("book")

    if e.legal_moves == 1:
        return "best", ["FORCED_MOVE"], [*flags, "forced"]
    if not e.stable:
        return None, ["UNSTABLE_SEARCH"], flags
    if e.book and loss < MISTAKE and not codes:
        return "book", ["BOOK_MATCH"], flags

    near = loss <= NEAR_BEST and not codes
    before = chance(e.before, e.white)
    if near and e.sacrifice and e.confirmed and played >= 48 and before is not None and before < 95:
        return "brilliant", ["SOUND_SACRIFICE", *(["ROOT_BEST"] if e.played_is_top else [])], flags
    second = chance(e.second, e.white)
    won_anyway = second is not None and second >= 75 and best >= 95
    if near and e.played_is_top and second is not None and best - second >= 15 and e.confirmed and not e.recapture and not won_anyway:
        return "great", ["ONLY_RESOURCE", "ROOT_BEST"], flags
    if e.played_is_top:
        return "best", ["ROOT_BEST", *codes], flags
    if (best >= 75 and played <= 60 and loss >= 15 and e.previous_loss is not None and e.previous_loss >= 10 and not gets_mated):
        return "miss", ["MISSED_OPPORTUNITY", *codes], flags
    if "MISSED_MATE" in codes and played >= 75:
        # Still winning: a slower win is an inaccuracy at most.
        return ("inaccuracy" if loss >= INACCURACY else "good"), codes, flags
    codes.append("WINNING_CHANCE_DROP")
    if loss >= BLUNDER:
        return "blunder", codes, flags
    if loss >= MISTAKE:
        return "mistake", codes, flags
    if loss >= INACCURACY:
        return "inaccuracy", codes, flags
    if loss >= GOOD:
        return "good", codes, flags
    return "excellent", ["NEAR_BEST", *[c for c in codes if c != "WINNING_CHANCE_DROP"]], flags
