"""P0 tools that read the board: static position features, opening, phases and endgame.

Static features are simple, published heuristics with a definition each. They are not the engine's own evaluation and
they do not explain it. Endgame conversion uses the engine's estimate, never a tablebase, and says so.
"""
from __future__ import annotations

import chess

from ..analysis import opening as book, phase
from .base import Availability, Evidence, Metric, ToolMetadata, ToolResult
from .metrics import SIDES, mover_chance

VALUES = {chess.PAWN: 1, chess.KNIGHT: 3, chess.BISHOP: 3, chess.ROOK: 5, chess.QUEEN: 9}
CENTER = (chess.D4, chess.E4, chess.D5, chess.E5)
DEFINITIONS = {
    "material": "Pawn 1, knight and bishop 3, rook 5, queen 9. White minus Black.",
    "development": "Knights and bishops no longer on their starting squares, per side.",
    "castled": "The king stands on g1/c1 (g8/c8) and the rook moved next to it.",
    "center": "Attacks on d4, e4, d5 and e5, per side. A square attacked twice counts twice.",
    "mobility": "Legal moves of the side, counted as if it were its turn.",
    "islands": "Groups of pawns on neighbouring files.",
    "doubled": "Extra pawns on a file that already has one of the same side.",
    "isolated": "Pawns with no pawn of their side on a neighbouring file.",
    "passed": "Pawns with no enemy pawn in front of them on their file or a neighbouring file.",
    "openFiles": "Files without pawns. Semi-open: without pawns of this side only.",
    "rooksOnOpenFiles": "Rooks on an open or semi-open file of their side.",
    "kingShield": "Own pawns on the three squares in front of the king, one and two ranks ahead.",
    "kingAttackers": "Enemy pieces that attack a square next to the king.",
}


def features(board: chess.Board) -> dict:
    """Every feature for both sides of one position."""
    out = dict(material=sum(v * (len(board.pieces(p, True)) - len(board.pieces(p, False))) for p, v in VALUES.items()))
    for color, side in ((chess.WHITE, "white"), (chess.BLACK, "black")):
        pawns = board.pieces(chess.PAWN, color)
        theirs = board.pieces(chess.PAWN, not color)
        files = sorted({chess.square_file(s) for s in pawns})
        islands = sum(1 for i, f in enumerate(files) if i == 0 or files[i - 1] != f - 1)
        doubled = len(pawns) - len(files)
        isolated = sum(1 for s in pawns if not any(chess.square_file(o) in (chess.square_file(s) - 1, chess.square_file(s) + 1) for o in pawns))
        ahead = (lambda s, o: chess.square_rank(o) > chess.square_rank(s)) if color else (lambda s, o: chess.square_rank(o) < chess.square_rank(s))
        passed = sum(1 for s in pawns if not any(abs(chess.square_file(o) - chess.square_file(s)) <= 1 and ahead(s, o) for o in theirs))
        home = (chess.B1, chess.G1, chess.C1, chess.F1) if color else (chess.B8, chess.G8, chess.C8, chess.F8)
        minors = [s for p in (chess.KNIGHT, chess.BISHOP) for s in board.pieces(p, color)]
        own_files = {chess.square_file(s) for s in pawns}
        all_files = own_files | {chess.square_file(s) for s in theirs}
        rooks = board.pieces(chess.ROOK, color)
        king = board.king(color)
        turn = board.copy(stack=False)
        turn.turn = color
        turn.ep_square = None
        out[side] = dict(
            development=sum(1 for s in minors if s not in home) if minors else 0,
            castled=_castled(board, color, king),
            center=sum(len(board.attackers(color, s)) for s in CENTER),
            mobility=turn.legal_moves.count(),
            islands=islands, doubled=doubled, isolated=isolated, passed=passed,
            openFiles=8 - len(all_files), semiOpenFiles=len(all_files - own_files),
            rooksOnOpenFiles=sum(1 for r in rooks if chess.square_file(r) not in own_files),
            kingShield=_shield(board, color, king), kingAttackers=_attackers(board, color, king))
    return out


def marks(board: chess.Board) -> dict:
    """The squares behind each feature, per side, so the board can show what a number counts."""
    names = lambda squares: sorted(chess.square_name(s) for s in squares)
    out = {}
    for color, side in ((chess.WHITE, "white"), (chess.BLACK, "black")):
        pawns, theirs = board.pieces(chess.PAWN, color), board.pieces(chess.PAWN, not color)
        file_of = chess.square_file
        ahead = (lambda s, o: chess.square_rank(o) > chess.square_rank(s)) if color else (lambda s, o: chess.square_rank(o) < chess.square_rank(s))
        home = (chess.B1, chess.G1, chess.C1, chess.F1) if color else (chess.B8, chess.G8, chess.C8, chess.F8)
        own_files = {file_of(s) for s in pawns}
        open_files = set(range(8)) - own_files - {file_of(s) for s in theirs}
        king = board.king(color)
        shield = []
        if king is not None:
            step = 1 if color else -1
            shield = [chess.square(f, r) for f in range(max(0, file_of(king) - 1), min(7, file_of(king) + 1) + 1)
                      for r in (chess.square_rank(king) + step, chess.square_rank(king) + 2 * step) if 0 <= r <= 7]
        zone = (chess.SquareSet(chess.BB_KING_ATTACKS[king]) | chess.SquareSet.from_square(king)) if king is not None else []
        out[side] = dict(
            development=names(s for p in (chess.KNIGHT, chess.BISHOP) for s in board.pieces(p, color) if s not in home),
            castled=names([king]) if king is not None and _castled(board, color, king) else [],
            center=names(s for s in CENTER if board.attackers(color, s)),
            doubled=names(s for s in pawns if sum(1 for o in pawns if file_of(o) == file_of(s)) > 1),
            isolated=names(s for s in pawns if not any(file_of(o) in (file_of(s) - 1, file_of(s) + 1) for o in pawns)),
            passed=names(s for s in pawns if not any(abs(file_of(o) - file_of(s)) <= 1 and ahead(s, o) for o in theirs)),
            openFiles=names(chess.square(f, r) for f in open_files for r in range(8)),
            semiOpenFiles=names(chess.square(f, r) for f in set(range(8)) - own_files - open_files for r in range(8)),
            rooksOnOpenFiles=names(r for r in board.pieces(chess.ROOK, color) if file_of(r) not in own_files),
            kingShield=names(s for s in shield if board.piece_at(s) == chess.Piece(chess.PAWN, color)),
            kingAttackers=names({a for s in zone for a in board.attackers(not color, s)}))
    return out


def _castled(board: chess.Board, color: bool, king: int | None) -> bool:
    rank = 0 if color else 7
    rook = board.pieces(chess.ROOK, color)
    return (king == chess.square(6, rank) and chess.square(5, rank) in rook) or (king == chess.square(2, rank) and chess.square(3, rank) in rook)


def _shield(board: chess.Board, color: bool, king: int | None) -> int:
    if king is None:
        return 0
    step = 1 if color else -1
    squares = [chess.square(f, r) for f in range(max(0, chess.square_file(king) - 1), min(7, chess.square_file(king) + 1) + 1)
               for r in (chess.square_rank(king) + step, chess.square_rank(king) + 2 * step) if 0 <= r <= 7]
    return sum(1 for s in squares if board.piece_at(s) == chess.Piece(chess.PAWN, color))


def _attackers(board: chess.Board, color: bool, king: int | None) -> int:
    if king is None:
        return 0
    zone = chess.SquareSet(chess.BB_KING_ATTACKS[king]) | chess.SquareSet.from_square(king)
    return len({a for s in zone for a in board.attackers(not color, s)})


def _boards(context) -> list[chess.Board]:
    board = chess.Board(context.game["initialFen"])
    boards = [board.copy()]
    for move in context.moves:
        board.push_uci(move["uci"])
        boards.append(board.copy())
    return boards


class _Static:
    def availability(self, runtime: dict) -> Availability:
        return Availability(available=True)

    def validate(self, settings: dict) -> None:
        pass


class Positional(_Static):
    metadata = ToolMetadata(id="positional", version="2", priority="P0", scope=("move", "game"), needs_review=False,
                            algorithm="Static features from the rules of chess, defined one by one, with the squares each one counts so the board "
                                      "can show them. Heuristics, not the engine's evaluation.")

    def run(self, request, context):
        boards = _boards(context)
        if request.ply:
            before, after = features(boards[request.ply - 1]), features(boards[request.ply])
            side = context.moves[request.ply - 1]["side"]
            changed = {k: dict(before=before[side][k], after=after[side][k]) for k in before[side] if before[side][k] != after[side][k]}
            return ToolResult(status="completed", data=dict(ply=request.ply, side=side, before=before, after=after, changed=changed, definitions=DEFINITIONS,
                                                            squares=dict(center=[chess.square_name(s) for s in CENTER]), marks=marks(boards[request.ply])),
                              metrics=(Metric(name="material", value=after["material"], unit="pawns"), Metric(name="changed", value=len(changed), unit="count")),
                              evidence=(Evidence(ply=request.ply, feature=",".join(sorted(changed))),))
        labels = phase.phases(boards, book.lookup(boards))["labels"]
        ends = {"start": 0, **{f"{name}End": max(i + 1 for i, label in enumerate(labels) if label == name) for name in phase.PHASES if name in labels}, "final": len(boards) - 1}
        snapshots = {name: dict(ply=ply, marks=marks(boards[ply]), **features(boards[ply])) for name, ply in ends.items()}
        material = [dict(ply=i, value=features(b)["material"]) for i, b in enumerate(boards)]
        return ToolResult(status="completed", data=dict(snapshots=snapshots, material=material, definitions=DEFINITIONS),
                          metrics=tuple(Metric(name=f"passed.{side}", value=snapshots["final"][side]["passed"], unit="count") for side in SIDES))


class Opening(_Static):
    metadata = ToolMetadata(id="opening", version="1", priority="P0", scope=("game",), needs_review=False,
                            algorithm=f"Positions of the CC0 lichess-org/chess-openings dataset ({book.version()}), matched without move counters, so "
                                      "transpositions count. Book ends at the first unknown position. Known continuations are dataset lines, with no claim "
                                      "about how often they are played.")

    def run(self, request, context):
        boards = _boards(context)
        found = book.lookup(boards)
        if not found["available"]:
            return ToolResult(status="unavailable", reason="NOT_FROM_START")
        last = boards[found["bookPlies"]]
        table = book.index()
        known = []
        for move in last.legal_moves:
            copy = last.copy(stack=False)
            copy.push(move)
            if (position := book.key(copy)) in table:
                known.append(dict(san=last.san(move), uci=move.uci(), named=list(table[position]) if table[position] else None))
        exit_move = context.moves[found["exitPly"] - 1] if found["exitPly"] else None
        return ToolResult(status="completed", metrics=(Metric(name="bookPlies", value=found["bookPlies"], unit="ply"), Metric(name="exitPly", value=found["exitPly"], unit="ply")),
                          data=dict(eco=found["eco"], name=found["name"], deepestPly=found["deepestPly"], bookPlies=found["bookPlies"], exitPly=found["exitPly"],
                                    exitMove=exit_move and dict(san=exit_move["san"], side=exit_move["side"]), known=sorted(known, key=lambda k: k["san"]),
                                    source=found["source"]))


class Phases(_Static):
    metadata = ToolMetadata(id="phase", version="1", priority="P0", scope=("game",),
                            algorithm=f"{phase.VERSION}: opening until the book ends (8 to 20 half-moves), endgame from little material on, middlegame between. "
                                      "Accuracy, centipawn loss and mistakes per phase come from the review.")

    def run(self, request, context):
        rows = context.review["rows"]
        summary = context.review["summary"]
        parts = {}
        for name in phase.PHASES:
            mine = {side: [r for r in rows if r["phase"] == name and r["side"] == side] for side in SIDES}
            parts[name] = dict(bounds=summary["phases"]["boundaries"].get(name), moves=summary["phases"]["counts"].get(name, 0),
                               **{side: dict(moves=len(mine[side]), accuracy=summary[side]["phases"].get(name),
                                             acpl=round(sum(v) / len(v), 1) if (v := [r["lossCp"] for r in mine[side] if r["lossCp"] is not None]) else None,
                                             mistakes=sum(r["classification"] in ("inaccuracy", "mistake", "miss", "blunder") for r in mine[side]))
                                  for side in SIDES})
        weakest = {side: min((p for p in phase.PHASES if parts[p][side]["accuracy"] is not None), key=lambda p: parts[p][side]["accuracy"], default=None) for side in SIDES}
        return ToolResult(status="completed", data=dict(phases=parts, weakest=weakest, version=summary["phases"]["version"], heuristic=True),
                          metrics=tuple(Metric(name=f"weakest.{side}", value=weakest[side]) for side in SIDES),
                          coverage=dict(analyzed=summary["coverage"]["analyzed"], total=summary["coverage"]["total"]))


class Endgame(_Static):
    metadata = ToolMetadata(id="endgame", version="1", priority="P0", scope=("game",), settings=dict(winning=75.0, losing=25.0),
                            algorithm="From the first endgame position: the engine's winning chance for each side, then whether the result kept it, "
                                      "with king distance from the centre and passed pawns. Engine estimates, not tablebase facts.")

    def run(self, request, context):
        rows = context.review["rows"]
        start = next((r for r in rows if r["phase"] == "endgame"), None)
        if start is None:
            return ToolResult(status="unavailable", reason="NO_ENDGAME")
        boards = _boards(context)
        result = context.game["result"]
        points = {"white": {"1-0": 1, "0-1": 0}.get(result, .5), "black": {"1-0": 0, "0-1": 1}.get(result, .5)}
        sides = {}
        for side in SIDES:
            chance = mover_chance(start["positionBefore"], side)
            task = "convert" if chance is not None and chance >= context.settings["winning"] else "defend" if chance is not None and chance <= context.settings["losing"] else "hold"
            kept = dict(convert=points[side] == 1, defend=points[side] >= .5, hold=points[side] >= .5)[task]
            color = side == "white"
            distance = [_center(b.king(color)) for b in boards[start["ply"] - 1:]]
            sides[side] = dict(chance=None if chance is None else round(chance, 1), task=task, done=kept, points=points[side],
                               kingCenter=round(sum(distance) / len(distance), 2), passedAtStart=features(boards[start["ply"] - 1])[side]["passed"],
                               mistakes=sum(r["classification"] in ("mistake", "miss", "blunder") for r in rows if r["phase"] == "endgame" and r["side"] == side))
        return ToolResult(status="completed", data=dict(startPly=start["ply"], sides=sides, source="engine-estimate"),
                          evidence=(Evidence(run_id=context.review["id"], ply=start["ply"], depth=start["positionBefore"].get("depth")),),
                          metrics=tuple(Metric(name=f"done.{side}", value=sides[side]["done"]) for side in SIDES))


def _center(square: int | None) -> float:
    """Chebyshev distance from the four central squares, 0 to 3."""
    if square is None:
        return 0.0
    f, r = chess.square_file(square), chess.square_rank(square)
    return float(max(max(3 - f, f - 4, 0), max(3 - r, r - 4, 0)))


TOOLS = (Positional, Opening, Phases, Endgame)
