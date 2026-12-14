"""P1 tools on optional engines: a second engine (LCZero), human move prediction (Maia) and endgame tables (Syzygy).

Each one is unavailable with a reason and setup steps until its engine, network or tables are installed.
"""
from __future__ import annotations

from pathlib import Path

import chess

from ..analysis import optional
from .base import Availability, Evidence, Metric, ToolMetadata, ToolResult, bounded
from .metrics import SIDES

SETUP = "docs/analysis/optional-engines.md"


def _settings(runtime: dict):
    return runtime["settings"]


def _lc0(runtime: dict) -> Availability | None:
    binary = _settings(runtime).lc0
    if not binary or not Path(binary).exists():
        return Availability(available=False, reason="NO_LC0", setup=SETUP)
    return None


class Tablebase:
    metadata = ToolMetadata(id="tablebase", version="2", priority="P1", scope=("move", "game"), needs_review=False, settings=dict(limit=300),
                            algorithm="Local Syzygy probe (python-chess) of every covered position: WDL and DTZ for the side to move, and the result "
                                      "of each legal move. A win that the halfmove clock plus DTZ pushes past 100 half-moves counts as a draw by the "
                                      "50-move rule, before the move and after each legal move with the clock it leaves. Positions with castling rights or more pieces than the tables are not covered.")

    def __init__(self, tables=optional.Tables):
        self._tables = tables

    def availability(self, runtime: dict) -> Availability:
        if not optional.table_files(_settings(runtime).syzygy):
            return Availability(available=False, reason="NO_TABLES", setup=SETUP)
        return Availability(available=True)

    def validate(self, settings: dict) -> None:
        bounded(settings, "limit", 1, 1000)

    def run(self, request, context):
        moves = [m for m in context.moves if not request.ply or m["ply"] == request.ply]
        positions, verdicts = 0, []
        with self._tables(context.runtime["settings"].syzygy) as tables:
            for move in moves[:int(context.settings["limit"])]:
                context.check()
                board = chess.Board(move["fenBefore"])
                before = tables.probe(board)
                if before is None:
                    continue
                positions += 1
                options = []
                for legal in board.legal_moves:
                    board.push(legal)
                    after, clock = tables.probe(board), board.halfmove_clock  # a capture or pawn move resets the clock
                    board.pop()
                    if after is not None:
                        theirs = _practical(after["wdl"], after["dtz"], clock)
                        options.append(dict(uci=legal.uci(), san=board.san(legal), wdl=-after["wdl"], dtz=after["dtz"], practical=FLIP[theirs]))
                practical = _practical(before["wdl"], before["dtz"], board.halfmove_clock)
                played = next((o for o in options if o["uci"] == move["uci"]), None)
                # Ranked by what the 50-move rule leaves of each result, then by the theoretical result and the distance.
                top = max(((RANK[o["practical"]], o["wdl"]) for o in options), default=None)
                best = sorted((o for o in options if (RANK[o["practical"]], o["wdl"]) == top), key=lambda o: abs(o["dtz"]) if top[1] > 0 else -abs(o["dtz"]))
                changed = played is not None and (played["wdl"] < before["wdl"] or RANK[played["practical"]] < RANK[practical])
                verdicts.append(dict(ply=move["ply"], side=move["side"], san=move["san"], result=optional.RESULTS[before["wdl"]], practical=practical,
                                     dtz=before["dtz"], played=played and optional.RESULTS[played["wdl"]], playedPractical=played and played["practical"],
                                     changed=changed, best=[o["san"] for o in best[:5]]))
            pieces = tables.pieces
        if not positions:
            return ToolResult(status="unavailable", reason="NOT_COVERED", data=dict(pieces=pieces))
        changes = {side: sum(v["changed"] for v in verdicts if v["side"] == side) for side in SIDES}
        return ToolResult(status="completed", coverage=dict(positions=positions, moves=len(moves)),
                          metrics=tuple(Metric(name=f"changes.{side}", value=changes[side], unit="count") for side in SIDES),
                          data=dict(positions=verdicts, changes=changes, pieces=pieces, source="syzygy"),
                          evidence=tuple(Evidence(ply=v["ply"], feature=f"{v['result']}->{v['played']}" if v["played"] != v["result"] else f"{v['practical']}->{v['playedPractical']} (50-move rule)")
                                         for v in verdicts if v["changed"]))


RANK = {"win": 1, "draw": 0, "loss": -1}
FLIP = {"win": "loss", "draw": "draw", "loss": "win"}


def _practical(wdl: int, dtz: int, clock: int) -> str:
    """With the halfmove clock: a win too far from a capture or pawn move is a draw under the 50-move rule."""
    if wdl == 2 and clock + abs(dtz) > 100:
        return "draw"
    if wdl == -2 and clock + abs(dtz) > 100:
        return "draw"
    return {2: "win", 1: "draw", 0: "draw", -1: "draw", -2: "loss"}[wdl]


class EngineComparison:
    metadata = ToolMetadata(id="engine-comparison", version="1", priority="P1", scope=("move", "game"), cost="heavy", settings=dict(nodes=800, limit=20),
                            algorithm="LCZero with the configured network searches the same positions as the review, with a node budget. For a game: "
                                      "the positions where the review saw the largest drop. Each engine keeps its own scale: moves, PVs and WDL are shown "
                                      "side by side with the rank of LCZero's move among Stockfish's lines, never averaged, and neither is taken as the truth.")

    def __init__(self, engine=optional.Lc0):
        self._engine = engine

    def availability(self, runtime: dict) -> Availability:
        if missing := _lc0(runtime):
            return missing
        weights = _settings(runtime).lc0_weights
        if not weights or not weights.is_file():
            return Availability(available=False, reason="NO_LC0_NETWORK", setup=SETUP)
        return Availability(available=True)

    def validate(self, settings: dict) -> None:
        if not 1 <= int(settings["nodes"]) <= 100_000 or not 1 <= int(settings["limit"]) <= 200:
            raise ValueError("budget")

    def run(self, request, context):
        rows = context.review["rows"]
        chosen = [r for r in rows if r["ply"] == request.ply] if request.ply else sorted(rows, key=lambda r: -(r["lossWinPct"] or 0))[:int(context.settings["limit"])]
        weights = context.runtime["settings"].lc0_weights
        found = []
        with self._engine(context.runtime["settings"].lc0, weights) as engine:
            name = engine.name
            for row in sorted(chosen, key=lambda r: r["ply"]):
                context.check()
                lc0 = engine.search(chess.Board(row["fenBefore"]), int(context.settings["nodes"]))
                stockfish = row["best"]["uci"] if row.get("best") else None
                rank = next((c["rank"] for c in row.get("candidates") or [] if c["uci"] == lc0["best"]), None)
                found.append(dict(ply=row["ply"], side=row["side"], played=row["san"], stockfish=row["best"] and row["best"]["san"],
                                  stockfishPv=(row.get("best") or {}).get("pvSan", [])[:8], stockfishCp=row["positionBefore"].get("whiteCp"),
                                  stockfishWdl=row["positionBefore"].get("wdl"), lc0=lc0, agree=lc0["best"] == stockfish, stockfishRank=rank,
                                  playedIsLc0=lc0["best"] == row["uci"]))
        agreement = round(sum(f["agree"] for f in found) / len(found), 3) if found else None
        return ToolResult(status="completed", coverage=dict(positions=len(found), moves=len(rows)),
                          metrics=(Metric(name="agreement", value=agreement, unit="share"), Metric(name="positions", value=len(found), unit="count"),
                                   Metric(name="outsideLines", value=sum(f["stockfishRank"] is None for f in found), unit="count")),
                          data=dict(positions=found, engine=name, network=weights.name, sha256=optional.digest(weights), nodes=int(context.settings["nodes"])),
                          evidence=tuple(Evidence(ply=f["ply"], pv=tuple(f["lc0"]["pv"])) for f in found))


class HumanDifficulty:
    metadata = ToolMetadata(id="human-difficulty", version="1", priority="P1", scope=("move", "game"), cost="engine", needs_review=False, uses_review=True,
                            settings=dict(rating=0, hard=0.1),
                            algorithm="A Maia network (CSSLab, GPL-3.0) at the level nearest the mover's rating gives the probability of each legal move "
                                      "for a human of that level, from one node. Difficulty = 1 - probability of the engine's best move. A prediction of "
                                      "human choices, not a judgement of move quality.")

    def __init__(self, engine=optional.Lc0):
        self._engine = engine

    def availability(self, runtime: dict) -> Availability:
        if missing := _lc0(runtime):
            return missing
        if not optional.maia_nets(_settings(runtime).maia):
            return Availability(available=False, reason="NO_MAIA", setup=SETUP)
        return Availability(available=True)

    def validate(self, settings: dict) -> None:
        if not 0 <= int(settings["rating"]) <= 4000:
            raise ValueError("rating")

    def run(self, request, context):
        nets = optional.maia_nets(context.runtime["settings"].maia)
        low, high = min(nets) - 100, max(nets) + 100
        ratings = {side: int(context.settings["rating"]) or context.game.get(f"{side}Rating") for side in SIDES}
        levels = {side: min(nets, key=lambda level: abs(level - r)) if r and low <= r <= high else None for side, r in ratings.items()}
        moves = [m for m in context.moves if (not request.ply or m["ply"] == request.ply) and levels[m["side"]]]
        if not moves:
            reason = "NO_RATING" if not any(ratings.values()) else "OUT_OF_RANGE"
            return ToolResult(status="unavailable", reason=reason, data=dict(ratings=ratings, supported=[low, high]))
        best = {r["ply"]: r["best"] for r in context.review["rows"] if r.get("best")} if context.review else {}
        found = []
        for level in sorted({levels[m["side"]] for m in moves}):
            with self._engine(context.runtime["settings"].lc0, nets[level]) as engine:
                for move in (m for m in moves if levels[m["side"]] == level):
                    context.check()
                    board = chess.Board(move["fenBefore"])
                    policy = engine.policy(board)
                    top = sorted(policy.items(), key=lambda item: -item[1])[:3]
                    engine_best = best.get(move["ply"])
                    p_best = policy.get(engine_best["uci"]) if engine_best else None
                    found.append(dict(ply=move["ply"], side=move["side"], san=move["san"], level=level, played=round(policy.get(move["uci"], 0.0), 4),
                                      best=engine_best and engine_best["san"], bestProbability=None if p_best is None else round(p_best, 4),
                                      difficulty=None if p_best is None else round(1 - p_best, 4), entropy=round(optional.entropy(policy), 3),
                                      human=[dict(san=board.san(chess.Move.from_uci(u)), probability=round(p, 4)) for u, p in top]))
        found.sort(key=lambda f: f["ply"])
        sides = {}
        for side in SIDES:
            mine = [f for f in found if f["side"] == side]
            sides[side] = dict(level=levels[side], rating=ratings[side], moves=len(mine),
                               played=round(sum(f["played"] for f in mine) / len(mine), 4) if mine else None,
                               hardFound=sum(1 for f in mine if f["bestProbability"] is not None and f["bestProbability"] < context.settings["hard"] and f["san"] == f["best"]))
        nets_used = {level: dict(file=nets[level].name, sha256=optional.digest(nets[level])) for level in sorted({f["level"] for f in found})}
        return ToolResult(status="completed" if len(found) == len([m for m in context.moves if not request.ply or m["ply"] == request.ply]) else "partial",
                          coverage=dict(moves=len(found)), warnings=("PREDICTION_NOT_QUALITY",) + (() if context.review else ("NO_REVIEW_FOR_DIFFICULTY",)),
                          metrics=tuple(Metric(name=f"played.{side}", value=sides[side]["played"], unit="share") for side in SIDES),
                          data=dict(moves=found, sides=sides, networks=nets_used, supported=[low, high]))


TOOLS = (Tablebase, EngineComparison, HumanDifficulty)
