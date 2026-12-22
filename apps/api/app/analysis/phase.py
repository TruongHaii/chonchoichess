"""phase_v1: monotonic opening, middlegame, endgame split, judged before each move."""
from __future__ import annotations

import chess

VERSION = "phase_v1"
VALUE = {chess.KNIGHT: 3, chess.BISHOP: 3, chess.ROOK: 5, chess.QUEEN: 9}
PHASES = ("opening", "middlegame", "endgame")


def is_endgame(board: chess.Board) -> bool:
    total = sum(v * (len(board.pieces(p, True)) + len(board.pieces(p, False))) for p, v in VALUE.items())
    return total <= 14 or (total <= 20 and not board.queens)


def phases(boards: list[chess.Board], opening: dict) -> dict:
    plies = len(boards) - 1
    if not opening["available"]:
        last_opening = 16
    elif opening["exitPly"] is None:
        last_opening = 20
    else:
        last_opening = min(20, max(8, opening["exitPly"] - 1))
    labels, endgame = [], False
    for ply in range(1, plies + 1):
        endgame = endgame or is_endgame(boards[ply - 1])
        labels.append("endgame" if endgame else "opening" if ply <= last_opening else "middlegame")
    return {"version": VERSION, "labels": labels,
            "boundaries": {name: ({"from": labels.index(name) + 1, "to": plies - labels[::-1].index(name)} if name in labels else None) for name in PHASES},
            "counts": {name: labels.count(name) for name in PHASES}}
