"""Evidence packets: everything the coach may say about one move, one game or one player, each fact with its own id.

A packet is built only from stored records: the game, its validated moves, one completed review of that game, and for a
player their own reviewed games. Nothing from another game, review or player can enter it. Names, PGN headers and notes
are data: they are copied as plain values and never placed where an instruction would be read.

Fact ids look like `ply50:played`, `ply50:best`, `ply50:cand2`, `game:white`, `plan:phases`. Lines have ids like
`pv:ply50:best`; each is an exact engine line from the review, or one checked by the engine for this question.
"""
from __future__ import annotations

from dataclasses import dataclass, field
import hashlib
import json

import chess
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db.models import AnalysisRun, Game, MoveAnalysis, PlayerGame
from ..errors import AppError
from ..services import games
from ..tools import features as feature_tool, tactics as tactic_tool

LEVELS = ("beginner", "intermediate", "advanced")
LANGUAGES = ("vi", "en")
MISSED = ("mistake", "blunder", "miss")
CONTEXT_VERSION = "coach_context_v1"


def number(ply: int, side: str, fullmove: int) -> str:
    """25. for White, 25... for Black."""
    return f"{fullmove}." if side == "white" else f"{fullmove}..."


# A weakness's figure under a name that says what it is, so that 82.3 is read as an accuracy and not as a share of errors.
WEAKNESS_FIGURE = {"phase": "accuracyPercent", "blunders": "blundersPerGame", "motif": "timesMissed", "clock": "errorsUnder30Seconds"}


def weakness_fact(packet, index: int, w: dict) -> None:
    packet.fact(f"plan:weakness{index}", kind=w["kind"], detail=w.get("detail"), **{WEAKNESS_FIGURE[w["kind"]]: w["value"]}, games=w["games"])


NOTES = {  # how to read the records, sent with every packet
    "eval": "Engine evaluation from White's point of view: + is good for White, - for Black. M+3: White mates in 3.",
    "winChance": "winChance, winChanceBefore, winChanceAfter and winChanceLoss are percentages for the side that made the move of that record (its field side).",
    "ply": "A ply is a half-move. moveNumber 25. is White's 25th move, 25... is Black's.",
    "learner": "learner is the player asking. Speak to them as you; the other player is their opponent.",
}


def eval_text(value: dict | None) -> str | None:
    """From White's point of view, like a chess program shows it: +0.58, -1.20, M+3 (White mates in 3), M-2."""
    if not value or value.get("kind") in (None, "unavailable"):
        return None
    if value["kind"] == "cp":
        return f"{value['whiteCp'] / 100:+.2f}"
    if value["kind"] == "mate":
        return f"M{value['mateWhite']:+d}"
    return {"white_win": "1-0", "black_win": "0-1", "draw": "1/2-1/2"}[value["terminal"]]


def mates(value: dict | None) -> bool:
    return bool(value) and value.get("kind") == "mate"


def r1(value: float | None) -> float | None:
    return None if value is None else round(float(value), 1)


@dataclass
class Packet:
    scope: str  # move | game | player
    language: str
    level: str
    game_id: str | None = None
    run_id: str | None = None
    ply: int | None = None
    player_id: int | None = None
    learner: str | None = None  # the colour of the player whose games these are, when known
    facts: dict[str, dict] = field(default_factory=dict)
    lines: dict[str, dict] = field(default_factory=dict)  # pvId: fen, uci, san, evidence
    fen: str | None = None  # the position a recommendation must be legal in
    sans: set[str] = field(default_factory=set)  # every move written anywhere in the packet

    def fact(self, key: str, **values) -> str:
        self.facts[key] = {k: v for k, v in values.items() if v is not None}
        return key

    def line(self, key: str, fen: str, uci: list[str], evidence: str) -> str | None:
        """Only a line that is legal from its position is kept, and only as far as it is legal."""
        board, sans, kept = chess.Board(fen), [], []
        for text in uci:
            try:
                move = chess.Move.from_uci(text)
            except ValueError:
                break
            if move not in board.legal_moves:
                break
            sans.append(board.san(move))
            kept.append(text)
            board.push(move)
        if not kept:
            return None
        self.lines[key] = dict(fen=fen, uci=kept, san=sans, evidence=evidence)
        self.sans.update(sans)
        return key

    def digest(self) -> str:
        return hashlib.sha256(json.dumps([self.facts, self.lines], sort_keys=True, default=str).encode()).hexdigest()[:16]

    def view(self) -> dict:
        """What the model reads: facts and lines, nothing else. Data, never instructions."""
        return dict(scope=self.scope, learner=self.learner, level=self.level, language=self.language, notes=NOTES, facts=self.facts,
                    lines={k: dict(san=v["san"], evidence=v["evidence"]) for k, v in self.lines.items()})


def _run(db: Session, game_id: str, run_id: str | None) -> AnalysisRun:
    """The given completed review of this game, or its latest complete one."""
    if run_id:
        run = db.get(AnalysisRun, run_id)
        if run is None or run.game_id != game_id or run.status != "completed":
            raise AppError("RUN_MISMATCH", 422, "This review is not a completed review of this game")
        return run
    found = db.scalars(select(AnalysisRun).where(AnalysisRun.game_id == game_id, AnalysisRun.status == "completed").order_by(AnalysisRun.finished_at.desc()))
    run = next((r for r in found if not r.summary_json["provisional"]), None)
    if run is None:
        raise AppError("NO_REVIEW", 409, "Analyse this game first: the coach explains reviewed games only")
    return run


def _learner(db: Session, game: Game, player_id: int | None) -> str | None:
    if player_id is None:
        return None
    link = db.get(PlayerGame, (player_id, game.id))
    if link is None:
        raise AppError("PLAYER_MISMATCH", 422, "This game is not one of this player's games")
    return link.player_color


def _game_facts(packet: Packet, game: Game, run: AnalysisRun) -> None:
    summary = run.summary_json
    opening = summary.get("opening") or {}
    packet.fact("game:info", white=game.white_name, black=game.black_name, whiteRating=game.white_rating, blackRating=game.black_rating,
                result=game.final_result, termination=game.termination, timeClass=game.time_class, plies=game.ply_count,
                learner=packet.learner, preset=run.preset, engine=(run.engine_json or {}).get("name"))
    if opening.get("available"):
        packet.fact("game:opening", eco=opening.get("eco"), name=opening.get("name"), bookPlies=opening.get("bookPlies"), exitPly=opening.get("exitPly"))
    for side in ("white", "black"):
        s = summary.get(side) or {}
        counts = {k: v for k, v in (s.get("counts") or {}).items() if v}
        phases = {k: r1(v) for k, v in (s.get("phases") or {}).items() if v is not None}
        packet.fact(f"game:{side}", accuracy=r1(s.get("accuracy")), acpl=r1(s.get("acpl")), moves=s.get("moves"), counts=counts, phaseAccuracy=phases)


def _move_facts(packet: Packet, row: MoveAnalysis, move, key: str = "", detail: bool = True) -> str:
    """The played move, the best move, other candidates and their exact lines. Returns the id of the played move."""
    key = key or f"ply{row.ply}"
    side = move.side
    evidence = row.evidence_json or {}
    played = row.played_json or {}
    best = row.best_json or {}
    label = number(row.ply, side, move.fullmove_no)
    packet.sans.add(move.san)
    played_id = packet.fact(f"{key}:played", ply=row.ply, moveNumber=label, side=side, san=move.san, uci=move.uci, classification=row.category,
                            phase=row.phase, book=row.book or None, lossCentipawns=row.loss_cp, winChanceLoss=r1(row.loss_win_pct),
                            winChanceBefore=r1(evidence.get("winChanceBefore")), winChanceAfter=r1(evidence.get("winChanceAfter")),
                            accuracy=r1(row.accuracy), evalBefore=eval_text(row.position_before), evalAfter=eval_text(row.position_after),
                            mate=True if mates(row.position_after) or mates(row.position_before) else None,
                            reasons=row.reason_codes or None, depth=(row.position_before or {}).get("depth"), clockMs=move.clock_ms)
    if played.get("pv"):
        pv = packet.line(f"pv:{key}:played", move.before_fen, played["pv"], played_id)
        if pv:
            packet.facts[played_id]["pvId"] = pv
            if len(packet.lines[pv]["san"]) > 1:
                packet.facts[played_id]["opponentBestReply"] = packet.lines[pv]["san"][1]
    if best.get("uci"):
        best_id = packet.fact(f"{key}:best", ply=row.ply, side=side, san=best.get("san"), uci=best["uci"],
                              winChance=r1(evidence.get("winChanceBest")), eval=eval_text(best.get("eval")), mate=True if mates(best.get("eval")) else None,
                              samePlayed=best["uci"] == move.uci or None)
        packet.sans.add(best.get("san") or "")
        if best.get("pv"):
            pv = packet.line(f"pv:{key}:best", move.before_fen, best["pv"], best_id)
            if pv:
                packet.facts[best_id]["pvId"] = pv
    if detail:
        for c in row.candidates or []:
            if c.get("rank", 1) == 1 or c.get("uci") in (best.get("uci"), move.uci):
                continue
            cid = packet.fact(f"{key}:cand{c['rank']}", ply=row.ply, side=side, rank=c["rank"], san=c.get("san"), uci=c.get("uci"),
                              eval=eval_text(c.get("eval")), mate=True if mates(c.get("eval")) else None)
            packet.sans.add(c.get("san") or "")
            if c.get("pv"):
                pv = packet.line(f"pv:{key}:cand{c['rank']}", move.before_fen, c["pv"], cid)
                if pv:
                    packet.facts[cid]["pvId"] = pv
        board = chess.Board(move.before_fen)
        played_move = chess.Move.from_uci(move.uci)
        motifs = tactic_tool.detect(board, played_move)
        reply = tactic_tool.counterplay(board, played_move)
        packet.fact(f"{key}:tactics", motifs=[m["motif"] for m in motifs] or None, squares=sorted({s for m in motifs for s in m["squares"]}) or None,
                    opponentChecks=reply["checks"] or None, opponentCaptures=[c["san"] for c in reply["captures"]] or None,
                    undefendedAfter=reply["undefended"] or None, opponentMateInOne=reply["mateInOne"] or None)
        packet.sans.update(reply["checks"])
        packet.sans.update(c["san"] for c in reply["captures"])
        if best.get("uci") and best["uci"] != move.uci:
            missed = tactic_tool.detect(board, chess.Move.from_uci(best["uci"]))
            if missed:
                packet.fact(f"{key}:bestTactics", motifs=[m["motif"] for m in missed], squares=sorted({s for m in missed for s in m["squares"]}))
        before, after = feature_tool.features(board), feature_tool.features(chess.Board(move.after_fen))
        changed = {name: dict(before=before[side][name], after=after[side][name]) for name in before[side] if before[side][name] != after[side][name]}
        packet.fact(f"{key}:position", materialWhiteMinusBlack=after["material"], changedForMover=changed or None)
    return played_id


def for_move(db: Session, factory, game_id: str, ply: int, run_id: str | None, language: str, level: str, player_id: int | None = None) -> Packet:
    game = games.game(db, game_id)
    if not 1 <= ply <= game.ply_count:
        raise AppError("PLY_OUT_OF_RANGE", 422, "The game is shorter than that")
    run = _run(db, game_id, run_id)
    moves = {m.ply: m for m in games.moves(factory, game_id)}
    rows = {r.ply: r for r in db.scalars(select(MoveAnalysis).where(MoveAnalysis.run_id == run.id, MoveAnalysis.ply.in_((ply - 1, ply, ply + 1))))}
    if ply not in rows:
        raise AppError("NO_REVIEW", 409, "This move has no stored review")
    packet = Packet("move", language, level, game_id=game_id, run_id=run.id, ply=ply, player_id=player_id, learner=_learner(db, game, player_id))
    _game_facts(packet, game, run)
    _move_facts(packet, rows[ply], moves[ply])
    for near in (ply - 1, ply + 1):  # the move before and the answer after, briefly
        if near in rows:
            _move_facts(packet, rows[near], moves[near], detail=False)
    packet.fen = moves[ply].before_fen
    return packet


def for_game(db: Session, factory, game_id: str, run_id: str | None, language: str, level: str, player_id: int | None = None, limit: int = 5) -> Packet:
    """Phase figures and the turning points of a game: never the whole PGN."""
    game = games.game(db, game_id)
    run = _run(db, game_id, run_id)
    moves = {m.ply: m for m in games.moves(factory, game_id)}
    packet = Packet("game", language, level, game_id=game_id, run_id=run.id, player_id=player_id, learner=_learner(db, game, player_id))
    _game_facts(packet, game, run)
    rows = list(db.scalars(select(MoveAnalysis).where(MoveAnalysis.run_id == run.id).order_by(MoveAnalysis.ply)))
    phases = (run.summary_json.get("phases") or {}).get("boundaries") or {}
    packet.fact("game:phases", **{k: v for k, v in phases.items() if v})
    turning = sorted((r for r in rows if (r.loss_win_pct or 0) >= 8 and not r.book), key=lambda r: (-(r.loss_win_pct or 0), r.ply))[:limit]
    for r in sorted(turning, key=lambda r: r.ply):
        _move_facts(packet, r, moves[r.ply], detail=False)
    packet.fact("game:turningPoints", plies=[r.ply for r in sorted(turning, key=lambda r: r.ply)] or None, threshold=8)
    return packet


def for_player(db: Session, player_id: int, language: str, level: str, minimum: int = 5) -> Packet:
    """The player's reviewed games only. Recurring claims need at least `minimum` of them."""
    from .plan import study  # the plan is pure arithmetic over stored reviews
    packet = Packet("player", language, level, player_id=player_id)
    plan = study(db, player_id, minimum)
    packet.fact("plan:sample", reviewedGames=plan["sample"]["reviewed"], storedGames=plan["sample"]["stored"], enough=plan["sample"]["enough"],
                minimum=minimum, first=plan["sample"]["first"], last=plan["sample"]["last"])
    packet.fact("plan:phases", **{k: v for k, v in plan["phases"].items() if v is not None})
    packet.fact("plan:mistakes", perGame=plan["mistakes"]["perGame"], byPhase=plan["mistakes"]["byPhase"], categories=plan["mistakes"]["categories"])
    for i, w in enumerate(plan["weaknesses"], 1):
        weakness_fact(packet, i, w)
    packet.fact("plan:practice", items=plan["practice"]["items"], solved=plan["practice"]["solved"], attempts=plan["practice"]["attempts"])
    return packet
