"""style_v1: how a player tends to play, from public, countable measures over many games.

Move measures (checks, captures, castling, queen trades, material left en prise, pawn moves) come from every stored game,
reviewed or not. Quality measures (accuracy and its spread, blunders) come from reviewed games only. Each measure has
its own sample size and a 95 % interval; below the minimum sample it is unavailable. These describe moves played,
not a personality, and they are not a rating.
"""
from __future__ import annotations

import math
from statistics import pstdev

import chess

from ..analysis import opening as book, phase
from ..analysis.sacrifice import offers
from .base import Availability, Metric, ToolMetadata, ToolResult
from .history import interval

FLANK = (0, 1, 6, 7)  # files a, b, g and h


def wilson(hits: int, n: int) -> dict | None:
    """A share with its 95 % Wilson interval."""
    if not n:
        return None
    p, z = hits / n, 1.96
    centre = (p + z * z / (2 * n)) / (1 + z * z / n)
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    return dict(share=round(p, 3), low=round(max(0.0, centre - half), 3), high=round(min(1.0, centre + half), 3), hits=hits, n=n)


def measure(game: dict) -> dict | None:
    """The player's side of one game, from its moves alone."""
    color = game["color"] == "white"
    board = chess.Board(game["initialFen"])
    own = checks = captures = pawns = flank = en_prise = 0
    castle, rival = None, None
    queens_off = endgame = None
    for ply, uci in enumerate(game["moves"], 1):
        move = chess.Move.from_uci(uci)
        mine = board.turn == color
        if mine:
            own += 1
            captures += board.is_capture(move)
            checks += board.gives_check(move)
            if board.piece_type_at(move.from_square) == chess.PAWN:
                pawns += 1
                flank += chess.square_file(move.from_square) in FLANK and 10 < ply <= 60
            if board.is_castling(move) and castle is None:
                castle = dict(ply=ply, side="short" if chess.square_file(move.to_square) == 6 else "long")
            if 10 < ply and offers(board, move):  # a sacrifice or an oversight: the moves alone cannot tell
                en_prise += 1
        elif board.is_castling(move) and rival is None:
            rival = "short" if chess.square_file(move.to_square) == 6 else "long"
        board.push(move)
        if queens_off is None and not board.queens:
            queens_off = ply
        if endgame is None and phase.is_endgame(board):
            endgame = ply
    if own < 10:
        return None
    return dict(own=own, checks=checks / own, captures=captures / own, pawns=pawns / own, flank=flank, enPrise=en_prise, castle=castle,
                opposite=bool(castle and rival and rival != castle["side"]), queensOff=queens_off, endgame=endgame,
                opening=_family(game))


def _family(game: dict) -> str | None:
    board = chess.Board(game["initialFen"])
    boards = [board.copy()]
    for uci in game["moves"][:30]:
        board.push_uci(uci)
        boards.append(board.copy())
    found = book.lookup(boards)
    return found["name"].split(":")[0] if found["name"] else None


class PlayingStyle:
    metadata = ToolMetadata(id="playing-style", version="1", priority="P0", scope=("player",), needs_review=False, needs_games=True,
                            settings=dict(timeClass="all", color="both", minGames=20, minReviewed=10, last=300),
                            algorithm="style_v1: per game, checks, captures and pawn moves per own move, flank pawn moves (a, b, g, h files, moves "
                                      "6-30), material left en prise (a move after which the opponent can win two points: a sacrifice or an oversight), castling and its move, opposite "
                                      "castling, queens off the board and endgame reached, opening family. Means with 95 % intervals, shares with Wilson "
                                      "intervals. The latest 300 games by default. Accuracy spread and blunders from reviewed games only. Descriptive, not a personality or a rating.")

    def availability(self, runtime: dict) -> Availability:
        return Availability(available=True)

    def validate(self, settings: dict) -> None:
        if settings["timeClass"] not in ("all", "bullet", "blitz", "rapid", "daily") or settings["color"] not in ("both", "white", "black"):
            raise ValueError("filter")
        if not 5 <= int(settings["minGames"]) <= 1000 or not 3 <= int(settings["minReviewed"]) <= 1000 or not 10 <= int(settings["last"]) <= 5000:
            raise ValueError("minimum")

    def run(self, request, context):
        s = context.settings
        keep = lambda g: (s["timeClass"] == "all" or g["timeClass"] == s["timeClass"]) and (s["color"] == "both" or g["color"] == s["color"])
        rows = []
        for game in [g for g in context.games if keep(g)][:int(s["last"])]:
            context.check()
            if (found := measure(game)) is not None:
                rows.append(found)
        reviewed = [g for g in context.history if keep(g)][:int(s["last"])]
        n = len(rows)
        moves = None
        if n >= int(s["minGames"]):
            castled = [r for r in rows if r["castle"]]
            families: dict[str, int] = {}
            for r in rows:
                families[r["opening"] or "unknown"] = families.get(r["opening"] or "unknown", 0) + 1
            moves = dict(
                checks=interval([r["checks"] * 100 for r in rows]), captures=interval([r["captures"] * 100 for r in rows]),
                pawns=interval([r["pawns"] * 100 for r in rows]), flank=interval([float(r["flank"]) for r in rows]),
                enPrise=wilson(sum(r["enPrise"] > 0 for r in rows), n), castled=wilson(len(castled), n),
                castleMove=interval([(r["castle"]["ply"] + 1) / 2 for r in castled]) if castled else None,
                long=wilson(sum(r["castle"]["side"] == "long" for r in castled), len(castled)),
                opposite=wilson(sum(r["opposite"] for r in castled), len(castled)),
                queensEarly=wilson(sum(1 for r in rows if r["queensOff"] and r["queensOff"] <= 40), n),
                endgame=wilson(sum(r["endgame"] is not None for r in rows), n), length=interval([float(r["own"]) for r in rows]),
                openings=dict(families=len(families), top=sorted(({"family": k, "games": v} for k, v in families.items()), key=lambda f: -f["games"])[:5]))
        quality = None
        if len(reviewed) >= int(s["minReviewed"]):
            sides = [g["summary"][g["color"]] for g in reviewed]
            accuracy = [x["accuracy"] for x in sides if x["accuracy"] is not None]
            quality = dict(accuracy=interval(accuracy), spread=round(pstdev(accuracy), 1) if len(accuracy) > 1 else None,
                           blunders=interval([float(x["counts"].get("blunder", 0)) for x in sides]), n=len(reviewed))
        if moves is None and quality is None:
            return ToolResult(status="unavailable", reason="TOO_FEW_GAMES", data=dict(games=n, reviewed=len(reviewed), minGames=int(s["minGames"]), minReviewed=int(s["minReviewed"])))
        return ToolResult(status="completed" if moves and quality else "partial", warnings=("DESCRIPTIVE_NOT_PERSONALITY",),
                          coverage=dict(games=n, reviewed=len(reviewed), stored=len(context.games)),
                          metrics=(Metric(name="games", value=n, unit="count"), Metric(name="reviewed", value=len(reviewed), unit="count")),
                          data=dict(moves=moves, quality=quality, games=n, reviewed=len(reviewed), version="style_v1",
                                    missing=[k for k, v in dict(moves=moves, quality=quality).items() if v is None]))


TOOLS = (PlayingStyle,)
