"""Practice positions from the player's own reviewed games.

An item is a position where the player chose a mistake, blunder or miss and the review holds a better move with its
exact engine line. Every stored candidate within `MARGIN` winning-chance points of the best is accepted. Another legal
move is accepted only after the engine checks it now with a bounded search; with no engine it is neither accepted nor
called wrong. Solutions never leave the server before the item is solved or revealed.
"""
from __future__ import annotations

from collections.abc import Callable
import time
import uuid

import chess
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from ..analysis.engine import Budget, Cancelled as EngineCancelled, EngineFailed
from ..analysis.scoring import Eval, chance
from ..db.models import AnalysisRun, Move, MoveAnalysis, TrainingAttempt, TrainingItem
from ..errors import AppError
from ..tools import tactics as tactic_tool
from .plan import MISSED, reviewed

MARGIN = 3.0  # winning-chance points
MIN_DROP = 10.0
DAY = 86_400
NAMES = {chess.PAWN: "pawn", chess.KNIGHT: "knight", chess.BISHOP: "bishop", chess.ROOK: "rook", chess.QUEEN: "queen", chess.KING: "king"}


def _eval(value: dict | None) -> Eval | None:
    if not value:
        return None
    fields = Eval.__dataclass_fields__
    return Eval(**{k: v for k, v in value.items() if k in fields})


def _san(fen: str, uci: list[str]) -> list[str]:
    board, out = chess.Board(fen), []
    for text in uci:
        move = chess.Move.from_uci(text)
        if move not in board.legal_moves:
            break
        out.append(board.san(move))
        board.push(move)
    return out


def build(db: Session, player_id: int, limit: int = 30, profile: str = "local") -> int:
    """Adds the missing items of the player's reviewed games, for one visitor of the public site or the owner. Returns how many are new."""
    added = 0
    have = set(db.execute(select(TrainingItem.run_id, TrainingItem.ply).where(TrainingItem.player_id == player_id, TrainingItem.profile == profile)).all())
    now = int(time.time())
    for game, link, run in reviewed(db, player_id):
        rows = db.execute(select(MoveAnalysis, Move).join(Move, (Move.game_id == game.id) & (Move.ply == MoveAnalysis.ply))
                          .where(MoveAnalysis.run_id == run.id, MoveAnalysis.category.in_(MISSED)).order_by(MoveAnalysis.ply))
        for row, move in rows:
            if move.side != link.player_color or (run.id, row.ply) in have or (row.loss_win_pct or 0) < MIN_DROP:
                continue
            best = row.best_json or {}
            if not best.get("uci") or not best.get("pv"):
                continue
            white = move.side == "white"
            top = chance(_eval(best.get("eval")), white)
            if top is None:
                continue
            solutions = []
            for c in row.candidates or []:
                value = chance(_eval(c.get("eval")), white)
                if value is not None and value >= top - MARGIN and c.get("uci") != move.uci and c.get("pv"):
                    solutions.append(dict(uci=c["uci"], san=c.get("san"), winChance=round(value, 1), line=_san(move.before_fen, c["pv"]), verifiedBy="stored"))
            if not any(s["uci"] == best["uci"] for s in solutions):
                solutions.insert(0, dict(uci=best["uci"], san=best.get("san"), winChance=round(top, 1), line=_san(move.before_fen, best["pv"]), verifiedBy="stored"))
            motifs = sorted({f["motif"] for f in tactic_tool.detect(chess.Board(move.before_fen), chess.Move.from_uci(best["uci"]))})
            db.add(TrainingItem(id=uuid.uuid4().hex, profile=profile, player_id=player_id, game_id=game.id, run_id=run.id, ply=row.ply, fen=move.before_fen, side=move.side,
                                played_uci=move.uci, solutions_json=solutions, best_chance=round(top, 1), margin=MARGIN, motifs_json=motifs,
                                state="new", hints=0, created_at=now, due_at=now))
            have.add((run.id, row.ply))
            added += 1
            if added >= limit:
                return added
    return added


def view(item: TrainingItem, attempts: list[TrainingAttempt] | None = None) -> dict:
    """What the page may show. Solutions and the played move only once the item is solved or revealed."""
    open_ = item.state in ("solved", "revealed")
    out = dict(id=item.id, gameId=item.game_id, runId=item.run_id, ply=item.ply, fen=item.fen, side=item.side, state=item.state, hints=item.hints,
               motifs=item.motifs_json if open_ or item.hints >= 1 else [], dueAt=item.due_at, createdAt=item.created_at,
               attempts=[dict(uci=a.uci, san=a.san, verdict=a.verdict, verifiedBy=a.verified_by, winChance=a.win_chance, createdAt=a.created_at) for a in attempts or []])
    if open_:
        board = chess.Board(item.fen)
        out.update(solutions=item.solutions_json, played=board.san(chess.Move.from_uci(item.played_uci)), bestChance=item.best_chance, margin=item.margin)
    return out


def item(db: Session, item_id: str, profile: str = "local") -> TrainingItem:
    """Only the asking visitor's own position: another visitor's is as unknown as a missing one."""
    found = db.get(TrainingItem, item_id)
    if found is None or found.profile != profile:
        raise AppError("TRAINING_NOT_FOUND", 404, "No such practice position")
    return found


def attempts(db: Session, item_id: str) -> list[TrainingAttempt]:
    return list(db.scalars(select(TrainingAttempt).where(TrainingAttempt.item_id == item_id).order_by(TrainingAttempt.created_at, TrainingAttempt.id)))


def hint(db: Session, item_id: str, profile: str = "local") -> dict:
    """First the theme, then the piece, then the square it moves from. Never the move itself."""
    found = item(db, item_id, profile)
    if found.state in ("solved", "revealed"):
        return dict(level=found.hints, text=None)
    found.hints = min(3, found.hints + 1)
    board = chess.Board(found.fen)
    best = chess.Move.from_uci(found.solutions_json[0]["uci"])
    piece = NAMES[board.piece_type_at(best.from_square)]
    hints = [dict(kind="motif", value=found.motifs_json or ["none"]), dict(kind="piece", value=piece),
             dict(kind="from", value=chess.square_name(best.from_square))]
    return dict(level=found.hints, hints=hints[:found.hints])


def reveal(db: Session, item_id: str, profile: str = "local") -> TrainingItem:
    found = item(db, item_id, profile)
    if found.state != "solved":
        found.state = "revealed"
        found.due_at = int(time.time()) + DAY
    return found


def attempt(db: Session, item_id: str, text: str, engine: Callable | None, depth: int = 16, seconds: float = 3.0, profile: str = "local") -> tuple[TrainingAttempt, TrainingItem]:
    """A move in UCI or SAN. Stored solutions first, then a bounded engine check, else unverified."""
    found = item(db, item_id, profile)
    board = chess.Board(found.fen)
    try:
        move = chess.Move.from_uci(text) if len(text) in (4, 5) and text[:2].isalnum() and text[1].isdigit() else board.parse_san(text)
    except ValueError:
        raise AppError("ILLEGAL_MOVE", 422, "This is not a legal move in this position") from None
    if move not in board.legal_moves:
        raise AppError("ILLEGAL_MOVE", 422, "This is not a legal move in this position")
    san, uci = board.san(move), move.uci()
    first = not attempts(db, found.id)
    known = next((s for s in found.solutions_json if s["uci"] == uci), None)
    verdict, by, value = "wrong", "stored", None
    if known:
        verdict, value = "correct", known["winChance"]
    elif uci == found.played_uci:
        verdict = "wrong"  # the move of the game, which the review already measured
    elif engine is None:
        verdict, by = "unverified", "none"
    else:
        try:
            running = engine()
            try:
                running.start()
                search = running.search(board.copy(), Budget(depth=depth, seconds=seconds), multipv=1, root=[move])
            finally:
                running.close()
            value = chance(search.lines[0].eval, found.side == "white")
            by = "engine"
            if value is not None and value >= found.best_chance - found.margin:
                verdict = "correct"
                line = [board.san(move)] + _san(_after(board, move), [m.uci() for m in search.lines[0].pv[1:]])
                found.solutions_json = [*found.solutions_json, dict(uci=uci, san=san, winChance=round(value, 1), line=line, verifiedBy="engine", depth=search.depth)]
        except (EngineFailed, EngineCancelled, OSError):
            verdict, by = "unverified", "none"
    row = TrainingAttempt(item_id=found.id, uci=uci, san=san, verdict=verdict, verified_by=by, win_chance=None if value is None else round(value, 1), created_at=int(time.time()))
    db.add(row)
    now = int(time.time())
    if verdict == "correct" and found.state != "revealed":
        found.state = "solved"
        found.due_at = now + (7 if first and found.hints == 0 else 3) * DAY
    elif verdict == "wrong" and found.state == "new":
        found.state = "tried"
    return row, found


def _after(board: chess.Board, move: chess.Move) -> str:
    copy = board.copy(stack=False)
    copy.push(move)
    return copy.fen()


def clear(db: Session, player_id: int | None = None, profile: str | None = None) -> int:
    query = delete(TrainingItem) if player_id is None else delete(TrainingItem).where(TrainingItem.player_id == player_id)
    if profile is not None:
        query = query.where(TrainingItem.profile == profile)
    return db.execute(query).rowcount
