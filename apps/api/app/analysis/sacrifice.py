"""Find moves that really offer a piece. The engine then checks the acceptance line."""
from __future__ import annotations

import chess

VALUE = {chess.PAWN: 1, chess.KNIGHT: 3, chess.BISHOP: 3, chess.ROOK: 5, chess.QUEEN: 9, chess.KING: 0}
MINIMUM = 2  # points given up after the exchange is resolved
CHECKED = 4  # plies of the acceptance line that must be playable


def material(board: chess.Board, color: chess.Color) -> int:
    return sum(v * (len(board.pieces(p, color)) - len(board.pieces(p, not color))) for p, v in VALUE.items())


def exchange(board: chess.Board, move: chess.Move) -> int:
    """Material won by the side to move when it captures and both sides may keep recapturing there."""
    gain = 1 if board.is_en_passant(move) else VALUE[board.piece_type_at(move.to_square)] if board.is_capture(move) else 0
    if move.promotion:
        gain += VALUE[move.promotion] - 1
    board.push(move)
    try:
        replies = [m for m in board.legal_moves if m.to_square == move.to_square]
        if not replies:
            return gain
        cheapest = min(replies, key=lambda m: VALUE[board.piece_type_at(m.from_square)] or 10)
        return gain - max(0, exchange(board, cheapest))
    finally:
        board.pop()


def offers(before: chess.Board, move: chess.Move) -> list[tuple[chess.Move, int]]:
    """Opponent captures of a piece that win at least MINIMUM after what this move captured."""
    taken = 1 if before.is_en_passant(move) else VALUE[before.piece_type_at(move.to_square)] if before.is_capture(move) else 0
    after = before.copy()
    after.push(move)
    found = []
    for reply in after.generate_legal_captures():
        target = after.piece_type_at(reply.to_square)
        if target is None or VALUE[target] < 3:
            continue
        net = exchange(after, reply) - taken
        if net >= MINIMUM:
            found.append((reply, net))
    return sorted(found, key=lambda row: -row[1])


def verify(after: chess.Board, line: list[chess.Move], mover: chess.Color, start: int) -> dict | None:
    """Material along the acceptance line. Winning it straight back is an exchange, not a sacrifice."""
    board, deltas, sans = after.copy(), [], []
    for step in line[:8]:
        if step not in board.legal_moves:
            break
        sans.append(board.san(step))
        board.push(step)
        deltas.append(material(board, mover) - start)
    if not deltas or deltas[0] > -MINIMUM or (len(deltas) > 1 and deltas[1] > -MINIMUM):
        return None
    if len(deltas) < CHECKED and not board.is_game_over():
        return None  # section 5.4: compensation over four to eight plies, unless the game ends sooner
    return {"line": [m.uci() for m in line[: len(deltas)]], "san": sans, "materialDelta": deltas}
