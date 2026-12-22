"""P0 tactics: rule-based detectors, checked against the engine's line from the review.

A detector only says that a pattern is on the board after a move. It becomes a verified tactic when the engine line
that starts with that move wins at least two points of material or ends in mate. Everything else is a possible motif.
The detectors are simple on purpose: they miss things (false negatives are expected) and say so.
"""
from __future__ import annotations

import chess

from ..analysis.sacrifice import VALUE, exchange, material, offers
from .base import Availability, Evidence, Metric, ToolMetadata, ToolResult, bounded
from .metrics import SIDES

MOTIFS = ("checkmate", "fork", "double-attack", "pin", "skewer", "discovered-attack", "hanging-piece", "back-rank", "sacrifice")
WORTH = 3  # a target worth attacking: a minor piece or more, or the king


def _value(board: chess.Board, square: int) -> int:
    piece = board.piece_at(square)
    return 100 if piece and piece.piece_type == chess.KING else VALUE[piece.piece_type] if piece else 0


def _targets(board: chess.Board, square: int, color: bool) -> set[int]:
    """Enemy pieces worth attacking that the piece on `square` attacks."""
    return {t for t in board.attacks(square) if (p := board.piece_at(t)) and p.color != color and _value(board, t) >= WORTH}


def _beyond(board: chess.Board, start: int, through: int) -> int | None:
    """The first piece behind `through`, seen from `start` along their line."""
    df, dr = chess.square_file(through) - chess.square_file(start), chess.square_rank(through) - chess.square_rank(start)
    if df and dr and abs(df) != abs(dr):
        return None
    step_f, step_r = (df > 0) - (df < 0), (dr > 0) - (dr < 0)
    f, r = chess.square_file(through) + step_f, chess.square_rank(through) + step_r
    while 0 <= f < 8 and 0 <= r < 8:
        if board.piece_at(chess.square(f, r)):
            return chess.square(f, r)
        f, r = f + step_f, r + step_r
    return None


def detect(before: chess.Board, move: chess.Move) -> list[dict]:
    """Patterns that this move creates, with the squares involved."""
    mover = before.turn
    after = before.copy(stack=False)
    after.push(move)
    found: list[dict] = []
    names = lambda squares: [chess.square_name(s) for s in squares]
    to = move.to_square
    # Something that was simply hanging, taken.
    if before.is_capture(move) and exchange(before, move) >= 2:
        found.append(dict(motif="hanging-piece", squares=names([to])))
    # One piece attacks two targets, and is safe or cheaper than both: a fork.
    forked = _targets(after, to, mover)
    if len(forked) >= 2 and (not after.is_attacked_by(not mover, to) or _value(after, to) < min(_value(after, t) for t in forked)):
        found.append(dict(motif="fork", squares=names([to, *sorted(forked)])))
    # The moved piece and another one attack new targets at once, or a double check.
    attackers = {s: _targets(after, s, mover) - _targets(before, s, mover) for s in chess.SquareSet(after.occupied_co[mover]) if s != to}
    fresh = {t for ts in attackers.values() for t in ts}
    if len(after.checkers()) >= 2 or (fresh and forked - fresh):
        found.append(dict(motif="double-attack", squares=names(sorted(fresh | forked | set(after.checkers())))))
    # A slider that unmasks another one: a discovered attack.
    for s, ts in attackers.items():
        if ts and before.piece_type_at(s) in (chess.BISHOP, chess.ROOK, chess.QUEEN) and move.from_square in chess.SquareSet(chess.between(s, next(iter(ts)))):
            found.append(dict(motif="discovered-attack", squares=names([s, *sorted(ts)])))
            break
    # Pins and skewers along the lines of the moved piece.
    if after.piece_type_at(to) in (chess.BISHOP, chess.ROOK, chess.QUEEN):
        for target in after.attacks(to):
            front = after.piece_at(target)
            if not front or front.color == mover:
                continue
            behind = _beyond(after, to, target)
            back = after.piece_at(behind) if behind is not None else None
            if not back or back.color == mover:
                continue
            if _value(after, behind) > _value(after, target) and _value(after, target) >= 1 and front.piece_type != chess.KING:
                found.append(dict(motif="pin", squares=names([to, target, behind]), absolute=back.piece_type == chess.KING))
            elif _value(after, target) > _value(after, behind) >= WORTH:
                found.append(dict(motif="skewer", squares=names([to, target, behind])))
    # Mate on the last rank, or the threat of it.
    rank = 7 if mover else 0
    if after.is_checkmate() and chess.square_rank(to) == rank and after.piece_type_at(to) in (chess.ROOK, chess.QUEEN):
        found.append(dict(motif="back-rank", squares=names([to, after.king(not mover)])))
    elif not after.is_check():
        threat = after.copy(stack=False)
        threat.push(chess.Move.null())
        for reply in threat.legal_moves:
            if chess.square_rank(reply.to_square) == rank and threat.piece_type_at(reply.from_square) in (chess.ROOK, chess.QUEEN) and threat.gives_check(reply):
                threat.push(reply)
                mate = threat.is_checkmate()
                threat.pop()
                if mate:
                    found.append(dict(motif="back-rank", squares=names([reply.to_square, after.king(not mover)]), threat=True))
                    break
    if after.is_checkmate() and not any(f["motif"] == "back-rank" for f in found):
        found.append(dict(motif="checkmate", squares=names([to, after.king(not mover)])))
    if offers(before, move):
        found.append(dict(motif="sacrifice", squares=names([to])))
    return found


def verify(before: chess.Board, line: list[str]) -> dict:
    """Material of the mover along the engine line from this position: two points or a mate make it a tactic."""
    mover, board = before.turn, before.copy(stack=False)
    start, sans = material(board, mover), []
    for uci in line[:10]:
        move = chess.Move.from_uci(uci)
        if move not in board.legal_moves:
            break
        sans.append(board.san(move))
        board.push(move)
    gain = material(board, mover) - start
    mate = board.is_checkmate() and board.turn != mover
    return dict(verified=gain >= 2 or mate, gain=gain, mate=mate, proof=sans, defense=sans[1] if len(sans) > 1 else None)


def counterplay(before: chess.Board, move: chess.Move) -> dict:
    """What the opponent can do back after the move: every check, every capture with the material it takes, and the
    mover's pieces left attacked and undefended. Legal moves only; whether any of it refutes the tactic is the engine line's call."""
    board = before.copy(stack=False)
    mover = board.turn
    board.push(move)
    worth = lambda piece: {chess.PAWN: 1, chess.KNIGHT: 3, chess.BISHOP: 3, chess.ROOK: 5, chess.QUEEN: 9}.get(piece.piece_type, 0) if piece else 0
    checks, captures = [], []
    for reply in board.legal_moves:
        if board.gives_check(reply):
            checks.append(board.san(reply))
        if board.is_capture(reply):
            taken = board.piece_at(reply.to_square) or (chess.Piece(chess.PAWN, mover) if board.is_en_passant(reply) else None)
            captures.append(dict(san=board.san(reply), value=worth(taken)))
    captures.sort(key=lambda c: (-c["value"], c["san"]))
    loose = sorted(chess.square_name(s) for s, piece in board.piece_map().items()
                   if piece.color == mover and piece.piece_type != chess.KING and board.attackers(not mover, s) and not board.attackers(mover, s))
    return dict(checks=sorted(checks)[:8], captures=captures[:8], undefended=loose, mateInOne=any(_mates(board, r) for r in board.legal_moves))


def _mates(board: chess.Board, reply: chess.Move) -> bool:
    board.push(reply)
    try:
        return board.is_checkmate()
    finally:
        board.pop()


class Tactics:
    metadata = ToolMetadata(id="tactics", version="2", priority="P0", scope=("move", "game"), settings=dict(threshold=10.0),
                            algorithm="Rule detectors for checkmate, fork, double attack, pin (absolute and relative), skewer, discovered attack, hanging piece, "
                                      "back-rank mate or threat and sacrifice, on the played and on the best move. A pattern is a verified tactic "
                                      "when the review's engine line from that move wins two points or mates; otherwise it is a possible motif. "
                                      "Simple detectors miss tactics: absence proves nothing. Counterplay lists the opponent's legal checks and "
                                      "captures after the move and the mover's attacked, undefended pieces.")

    def availability(self, runtime: dict) -> Availability:
        return Availability(available=True)

    def validate(self, settings: dict) -> None:
        bounded(settings, "threshold", 0, 100, whole=False)

    def run(self, request, context):
        rows = [r for r in context.review["rows"] if not request.ply or r["ply"] == request.ply]
        events = []
        for row in rows:
            context.check()
            board = chess.Board(row["fenBefore"])
            played = chess.Move.from_uci(row["uci"])
            best = chess.Move.from_uci(row["best"]["uci"]) if row.get("best") else None
            for which, move, line in (("played", played, row["played"].get("pv") or [row["uci"]]), ("best", best, (row.get("best") or {}).get("pv") or [])):
                if move is None or (which == "best" and move == played):
                    continue
                motifs = detect(board, move)
                if not motifs:
                    continue
                proof = verify(board, line if line and line[0] == move.uci() else [move.uci()])
                kind = "played" if which == "played" else "missed" if (row["lossWinPct"] or 0) >= context.settings["threshold"] else "alternative"
                events.append(dict(ply=row["ply"], side=row["side"], kind=kind, san=board.san(move), motifs=motifs, **proof,
                                   counterplay=counterplay(board, move), depth=row["positionBefore"].get("depth")))
        counts = {side: {m: sum(1 for e in events if e["side"] == side and e["verified"] and e["kind"] == "played" and any(x["motif"] == m for x in e["motifs"]))
                         for m in MOTIFS} for side in SIDES}
        missed = {side: sum(1 for e in events if e["side"] == side and e["kind"] == "missed" and e["verified"]) for side in SIDES}
        return ToolResult(status="completed", warnings=("FALSE_NEGATIVES_EXPECTED",),
                          coverage=dict(analyzed=len(rows), total=context.review["summary"]["coverage"]["total"]),
                          metrics=(*(Metric(name=f"missed.{side}", value=missed[side], unit="count") for side in SIDES),
                                   Metric(name="verified", value=sum(e["verified"] for e in events), unit="count")),
                          data=dict(events=events, played=counts, missed=missed),
                          evidence=tuple(Evidence(run_id=context.review["id"], ply=e["ply"], pv=tuple(e["proof"]), depth=e["depth"]) for e in events if e["verified"]))


TOOLS = (Tactics,)
