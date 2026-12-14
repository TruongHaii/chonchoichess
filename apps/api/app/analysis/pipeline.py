"""Review one game. Root scores grade moves, consecutive positions give accuracy, and both are kept apart."""
from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Callable, Iterator

import chess

from . import classification, opening as book, phase, sacrifice, scoring
from .engine import Budget, Cancelled, EngineFailed, Line, Search, legal
from .performance import estimate
from .scoring import Eval, chance, white_chance

VERSION = "pipeline_v5"  # v4 keeps the WDL of every evaluation; v5 compares every candidate and checks sacrifices over four plies


@dataclass(frozen=True)
class Preset:
    name: str
    depth: int
    seconds: float
    multipv: int

    @property
    def budget(self) -> Budget:
        return Budget(self.depth, self.seconds)

    @property
    def deeper(self) -> Budget:
        return Budget(self.depth + 4, self.seconds * 3)


# Deep is a whole-game opt-in. Its time is bounded by the job limit like every review; the deep-check tool re-searches only critical moments.
PRESETS = {"quick": Preset("quick", 13, 2.0, 2), "standard": Preset("standard", 18, 10.0, 3), "deep": Preset("deep", 24, 30.0, 5)}


def versions() -> dict:
    return dict(pipeline=VERSION, scoring=scoring.VERSION, accuracy=scoring.ACCURACY_ALGORITHM, classifier=classification.VERSION, phase=phase.VERSION, book=book.version())


def terminal(board: chess.Board, final: bool, result: str) -> Eval | None:
    """Only the rules end a position. A resignation or lost clock keeps the engine's evaluation.

    Some stored games went on after an automatic draw, for example under older rules. Such a position was not their end.
    """
    outcome = board.outcome()
    if outcome and (final or not any(board.legal_moves)):
        return Eval("terminal", terminal={True: "white_win", False: "black_win", None: "draw"}[outcome.winner], source="rules")
    if final and result == "1/2-1/2" and (board.is_repetition(3) or board.is_fifty_moves()):
        return Eval("terminal", terminal="draw", source="rules")
    return None


@dataclass
class Root:
    """Best and played move of one position, compared at one budget."""
    best: Line | None
    played: Line | None
    second: Line | None
    lines: tuple[Line, ...]
    top: bool
    stable: bool
    searches: list[dict]


def _better(a: Eval, b: Eval, white: bool) -> bool:
    """a is strictly stronger than b for the mover."""
    def rank(e: Eval) -> tuple[float, float]:
        sign = 1 if white else -1
        if e.kind == "mate":
            mine = e.mateWhite * sign
            return (2, -mine) if mine > 0 else (0, -mine)
        return 1, e.whiteCp * sign
    return rank(a) > rank(b)


def _shared(one: Line, other: Line) -> int | None:
    """The depth that both moves can reach, or None when they were already judged at the same one."""
    depths = one.eval.depth, other.eval.depth
    return None if None in depths or depths[0] == depths[1] else min(depths)


def _note(kind: str, s: Search) -> dict:
    return dict(kind=kind, depth=s.depth, targetDepth=s.target, nodes=s.nodes, ms=s.ms, multipv=len(s.lines))


class Review:
    """`engine` needs start() and search(). Tests pass a scripted one."""

    def __init__(self, engine, preset: Preset, parsed, cancelled: Callable[[], bool] = lambda: False):
        self.engine, self.preset, self.parsed, self.cancelled = engine, preset, parsed, cancelled
        self.opening = book.lookup(parsed.boards)
        self.phases = phase.phases(parsed.boards, self.opening)
        self.failures = 0

    def _search(self, board: chess.Board, budget: Budget, multipv: int = 1, root=None) -> Search | None:
        """One retry on a fresh process. After that the position is unavailable, never guessed."""
        for attempt in (1, 2):
            if self.cancelled():
                raise Cancelled
            try:
                found = self.engine.search(board, budget, multipv, root, self.cancelled)
                self.failures = 0
                return found
            except EngineFailed:
                self.failures += 1
                if self.failures >= 6:
                    raise
                self.engine.start()
        return None

    def run(self) -> Iterator[dict]:
        boards, plies = self.parsed.boards, len(self.parsed.moves)
        position = self._position(0)
        previous_loss = None
        for ply in range(1, plies + 1):
            following = self._position(ply)
            row = self._ply(ply, position, following, previous_loss)
            previous_loss = row["lossWinPct"] if row["classification"] else None
            yield row
            position = following
        assert len(boards) == plies + 1

    def _position(self, index: int) -> tuple[Eval, Search | None]:
        board = self.parsed.boards[index]
        ended = terminal(board, index == len(self.parsed.moves), self.parsed.result)
        if ended:
            return ended, None
        found = self._search(board, self.preset.budget, self.preset.multipv)
        return (found.lines[0].eval, found) if found else (Eval("unavailable", reason="ENGINE_FAILED"), None)

    def _root(self, board: chess.Board, move: chess.Move, found: Search, budget: Budget) -> Root:
        white, lines, notes = board.turn, found.lines, [_note("root", found)]
        best, second = lines[0], lines[1] if len(lines) > 1 else None
        played = next((line for line in lines if line.move == move), None)
        if played is None:
            # The time limit may have ended the wide search early. The played move goes as deep as the others came, and no deeper.
            extra = self._search(board, Budget(min(budget.depth, best.eval.depth or budget.depth), budget.seconds), 1, [move])
            if extra is None:
                return Root(best, None, second, lines, False, False, notes)
            played = extra.lines[0]
            notes.append(_note("played", extra))
        goal = budget.depth + 2 if _better(played.eval, best.eval, white) else _shared(best, played)
        for _ in range(2):
            if goal is None:
                break
            # The wider search missed the move, or the two were not searched equally deep. They are compared in one search,
            # with every other candidate of the wide search, so a move left out cannot be stronger than the one called best.
            moves = [best.move, move, *(line.move for line in lines if line.move not in (best.move, move))]
            again = self._search(board, Budget(goal, budget.seconds * 2), len(moves), moves)
            if again is None or {line.move for line in again.lines} != set(moves):
                return Root(best, played, second, lines, False, False, notes)
            notes.append(_note("comparison", again))
            lines = again.lines
            best, second = lines[0], lines[1]
            played = next(line for line in lines if line.move == move)
            goal = _shared(best, played)
        exact = all(line.eval.bound == "exact-or-unspecified" for line in (best, played))
        return Root(best, played, second, lines, best.move == move, exact and goal is None, notes)

    def _ply(self, ply: int, before: tuple[Eval, Search | None], after: tuple[Eval, Search | None], previous_loss: float | None) -> dict:
        board, move = self.parsed.boards[ply - 1], self.parsed.moves[ply - 1]
        white, in_book = board.turn, ply <= self.opening["bookPlies"]
        root = self._root(board, move, before[1], self.preset.budget) if before[1] else Root(None, None, None, (), False, False, [])
        earlier = self.parsed.moves[ply - 2] if ply > 1 else None
        legal_count = board.legal_moves.count()

        def runner_up(r: Root) -> Eval | None:
            """A limit such as "at most -3" is not a score, so it cannot prove a gap."""
            usable = r.top and r.second and r.second.eval.bound == "exact-or-unspecified" and _shared(r.best, r.second) is None
            return r.second.eval if usable else None

        def judge(r: Root, confirmed: bool, offer: dict | None):
            return classification.classify(classification.Evidence(
                white=white, legal_moves=legal_count, played_is_top=r.top, best=r.best and r.best.eval, played=r.played and r.played.eval,
                second=runner_up(r), book=in_book, stable=r.stable, confirmed=confirmed, sacrifice=offer, previous_loss=previous_loss, before=before[0],
                recapture=bool(earlier and board.is_capture(move) and earlier.to_square == move.to_square and self.parsed.boards[ply - 2].is_capture(earlier))))

        offers = sacrifice.offers(board, move)
        category, codes, flags = judge(root, True, dict(candidate=True) if offers else None)
        confirmation, offer = None, None
        if category in ("brilliant", "great"):
            # A special label needs a second look at a higher common budget.
            deep = self._search(board, self.preset.deeper, max(3, self.preset.multipv))
            checked = self._root(board, move, deep, self.preset.deeper) if deep else None
            if checked and checked.played:
                if category == "brilliant":
                    offer = self._sacrifice(board, move, offers)
                root, confirmation = checked, dict(firstLook=category, searches=checked.searches)
                category, codes, flags = judge(root, True, offer)
            else:
                category, codes, flags = judge(root, False, None)
        elif offers:
            category, codes, flags = judge(root, False, None)

        best, played = root.best and root.best.eval, root.played and root.played.eval
        win_best, win_played = chance(best, white), chance(played, white)
        loss = None if win_best is None or win_played is None or not root.stable else max(0.0, win_best - win_played)
        accuracy_loss = scoring.chance_loss(before[0], after[0], white)
        if loss is not None and accuracy_loss is not None and abs(accuracy_loss - loss) >= 15:
            flags = [*flags, "inconsistent"]
        reached = before[1] is not None and (before[1].depth or 0) >= self.preset.depth
        confidence = "none" if category is None else "low" if "inconsistent" in flags else "high" if confirmation or reached else "medium"
        second_gap = None
        if runner_up(root) and win_best is not None:
            second_gap = win_best - chance(runner_up(root), white)
        return dict(
            ply=ply, side="white" if white else "black", san=board.san(move), uci=move.uci(), fenBefore=board.fen(), fenAfter=self.parsed.boards[ply].fen(),
            positionBefore=asdict(before[0]), positionAfter=asdict(after[0]), best=_line(board, root.best), played=_line(board, root.played, move),
            candidates=[dict(rank=n, **_line(board, line)) for n, line in enumerate(root.lines, 1)], lossCp=scoring.centipawn_loss(best, played, white) if root.stable else None,
            lossWinPct=loss, accuracy=scoring.move_accuracy(accuracy_loss), classification=category, reasonCodes=codes, flags=flags,
            phase=self.phases["labels"][ply - 1], book=in_book, confidence=confidence,
            evidence=dict(legalMoves=legal_count, winChanceBefore=chance(before[0], white), winChanceAfter=chance(after[0], white), winChanceBest=win_best,
                          winChancePlayed=win_played, secondGap=second_gap, previousOpponentLoss=previous_loss, sacrifice=offer, confirmation=confirmation,
                          searches=root.searches))

    def _sacrifice(self, board: chess.Board, move: chess.Move, offers) -> dict | None:
        """Every checked way to take the piece must leave the mover fine, and the best one must really cost material."""
        after, start, proof = self._after(board, move), sacrifice.material(board, board.turn), None
        for reply, _net in offers[:3]:
            taken = after.copy()
            taken.push(reply)
            if taken.is_game_over():
                if taken.outcome().winner != board.turn:
                    return None
                continue
            found = self._search(taken, self.preset.budget, 1)
            if found is None or chance(found.lines[0].eval, board.turn) < 48:
                return None
            line = [reply, *found.lines[0].pv]
            checked = sacrifice.verify(after, line, board.turn, start)
            if checked and proof is None:
                proof = {**checked, "winChanceAfterAccepting": chance(found.lines[0].eval, board.turn), "branchesChecked": min(3, len(offers))}
        return proof

    @staticmethod
    def _after(board: chess.Board, move: chess.Move) -> chess.Board:
        copy = board.copy()
        copy.push(move)
        return copy


def _line(board: chess.Board, line: Line | None, move: chess.Move | None = None) -> dict | None:
    if line is None:
        return None if move is None else dict(uci=move.uci(), san=board.san(move), eval=asdict(Eval("unavailable", reason="ENGINE_FAILED")), pv=[], pvSan=[])
    copy, names = board.copy(stack=False), []
    for step in legal(board, line.pv):
        names.append(copy.san(step))
        copy.push(step)
    return dict(uci=line.move.uci(), san=names[0], eval=asdict(line.eval), pv=[m.uci() for m in line.pv[:len(names)]], pvSan=names)


def summarize(rows: list[dict], plies: int, opening: dict, phases: dict) -> dict:
    """Aggregates over the stored rows. Incomplete coverage is marked provisional."""
    chances: list[float | None] = [None] * (plies + 1)
    for row in rows:
        chances[row["ply"] - 1] = white_chance(Eval(**row["positionBefore"]))
        chances[row["ply"]] = white_chance(Eval(**row["positionAfter"]))
    weight = scoring.weights(chances)

    def side(name: str) -> dict:
        mine = [r for r in rows if r["side"] == name]
        score = lambda chosen: scoring.aggregate([r["accuracy"] for r in chosen], [weight[r["ply"] - 1] for r in chosen])
        losses = [r["lossCp"] for r in mine]
        found = dict(moves=len(mine), accuracy=score(mine), acpl=scoring.mean(losses), acplMoves=sum(v is not None for v in losses),
                     counts={c: sum(r["classification"] == c for r in mine) for c in classification.CATEGORIES},
                     pending=sum(r["classification"] is None for r in mine), forced=sum("forced" in r["flags"] for r in mine),
                     phases={p: score([r for r in mine if r["phase"] == p]) for p in phase.PHASES})
        return dict(found, performance=estimate(found))
    scored = sum(r["accuracy"] is not None for r in rows)
    graded = sum(r["classification"] is not None for r in rows)
    return dict(provisional=min(scored, graded) < plies, coverage=dict(analyzed=len(rows), scored=scored, total=plies), white=side("white"), black=side("black"),
                opening=opening, phases={k: phases[k] for k in ("version", "boundaries", "counts")})
