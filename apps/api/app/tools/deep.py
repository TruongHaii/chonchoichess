"""Deep re-check: the critical moments of a review searched again with a much larger budget.

The stored review is never changed. The two searches are shown side by side with their depths, so a reader sees whether a
finding holds when Stockfish looks further, and the review stays comparable with others made at the same level.
"""
from __future__ import annotations

import chess

from ..analysis import scoring
from ..analysis.engine import Budget
from .base import Availability, Evidence, Metric, ToolMetadata, ToolResult

LIMITS = dict(limit=(1, 10), depth=(16, 30), seconds=(1.0, 60.0))


def _eval(line) -> dict:
    return dict(whiteCp=line.eval.whiteCp, mateWhite=line.eval.mateWhite, wdl=line.eval.wdl)


class DeepCheck:
    metadata = ToolMetadata(
        id="deep-check", version="1", priority="P0", scope=("game",), requires=("critical-moments",), cost="engine", needs_engine=True,
        settings=dict(limit=3, depth=24, seconds=20.0),
        algorithm="Each critical moment is searched again by Stockfish to the chosen depth with five lines, and the played move "
                  "on its own with the same budget, as the review does. The loss in winning chance uses the review's formula and "
                  "is set beside the stored one, with both depths. The stored review is not changed.")

    def availability(self, runtime: dict) -> Availability:
        return Availability(available=True) if runtime.get("engine") else Availability(available=False, reason="NO_ENGINE")

    def validate(self, settings: dict) -> None:
        for name, (low, high) in LIMITS.items():
            value = settings[name]
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not low <= value <= high or (isinstance(low, int) and value != int(value)):
                raise ValueError(name)

    def run(self, request, context):
        s = context.settings
        budget = Budget(int(s["depth"]), float(s["seconds"]))
        moments = list(context.results["critical-moments"].data.get("moments", []))[: int(s["limit"])]
        rows = {r["ply"]: r for r in context.review["rows"]}
        board = chess.Board(context.game["initialFen"])
        before = {}
        for move in context.moves:
            before[move["ply"]] = board.copy()
            board.push_uci(move["uci"])
        found, evidence = [], []
        for moment in moments:
            context.check()
            position, row = before[moment["ply"]], rows[moment["ply"]]
            played = chess.Move.from_uci(context.moves[moment["ply"] - 1]["uci"])
            white = position.turn == chess.WHITE
            wide = context.engine.search(position, budget, 5, None, context.flag.is_set)
            if wide is None or not wide.lines:
                found.append(dict(ply=moment["ply"], side=moment["side"], played=moment["san"], unavailable=True))
                continue
            ranks = [line.move for line in wide.lines]
            own = next((line for line in wide.lines if line.move == played), None)
            if own is None:  # outside the five lines: the played move gets a search of its own, with the same budget
                alone = context.engine.search(position, budget, 1, [played], context.flag.is_set)
                own = alone.lines[0] if alone and alone.lines else None
            best = wide.lines[0]
            loss = scoring.chance_loss(best.eval, own.eval if own else None, white)
            stored_best = (row.get("best") or {}).get("uci")
            found.append(dict(
                ply=moment["ply"], side=moment["side"], played=moment["san"],
                stored=dict(best=moment.get("best"), drop=moment.get("drop"), depth=row["positionBefore"].get("depth")),
                deep=dict(best=position.san(best.move), pv=_pv(position, best.pv), eval=_eval(best), played=_eval(own) if own else None,
                          drop=None if loss is None else round(loss, 1), depth=wide.depth, nodes=wide.nodes, ms=wide.ms,
                          playedRank=ranks.index(played) + 1 if played in ranks else None),
                sameBest=stored_best == best.move.uci()))
            evidence.append(Evidence(run_id=context.review["id"], ply=moment["ply"], pv=tuple(m.uci() for m in best.pv[:8]), depth=wide.depth))
        threshold = context.results["critical-moments"].data.get("threshold", 10.0)
        checked = [f for f in found if not f.get("unavailable")]
        held = sum(1 for f in checked if f["deep"]["drop"] is not None and f["deep"]["drop"] >= threshold)
        return ToolResult(
            status="completed" if len(checked) == len(found) else "partial", reason=None if len(checked) == len(found) else "SOME_UNAVAILABLE",
            metrics=(Metric(name="checked", value=len(checked), unit="count"), Metric(name="held", value=held, unit="count"),
                     Metric(name="newBest", value=sum(1 for f in checked if not f["sameBest"]), unit="count")),
            data=dict(moments=found, threshold=threshold, budget=dict(depth=budget.depth, seconds=budget.seconds)),
            evidence=tuple(evidence), coverage=dict(moments=len(found)))


def _pv(board: chess.Board, moves) -> list[str]:
    board, sans = board.copy(), []
    for move in list(moves)[:8]:
        if move not in board.legal_moves:
            break
        sans.append(board.san(move))
        board.push(move)
    return sans


TOOLS = (DeepCheck,)
