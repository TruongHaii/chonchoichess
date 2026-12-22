"""P0 tools that read a stored review: losses, chances, accuracy, candidate lines, critical moments and expected points.

They compute nothing the review did not measure. Each result names the review it comes from and how much of the game
that review covers. Centipawns are compared only with centipawns, and a mate stays a mate.
"""
from __future__ import annotations

from statistics import fmean

from ..analysis import scoring
from ..analysis.scoring import Eval
from .base import Availability, Evidence, Metric, ToolMetadata, ToolResult, bounded

SIDES = ("white", "black")
BUCKETS = ((0, 10), (10, 25), (25, 50), (50, 100), (100, 200), (200, 300), (300, None))


class _Stored:
    """Shared by the tools that read only the review."""
    metadata: ToolMetadata

    def availability(self, runtime: dict) -> Availability:
        return Availability(available=True)

    def validate(self, settings: dict) -> None:
        pass

    @staticmethod
    def rows(request, context) -> list[dict]:
        rows = list(context.review["rows"])
        return [r for r in rows if r["ply"] == request.ply] if request.ply else rows

    @staticmethod
    def coverage(context) -> dict[str, int]:
        summary = context.review["summary"]["coverage"]
        return dict(analyzed=summary["analyzed"], scored=summary["scored"], total=summary["total"])

    @staticmethod
    def evidence(context, rows, depth=lambda r: r["positionBefore"].get("depth")) -> tuple[Evidence, ...]:
        return tuple(Evidence(run_id=context.review["id"], ply=r["ply"], depth=depth(r), pv=tuple((r.get("best") or {}).get("pv", ())[:8])) for r in rows)

    @staticmethod
    def warnings(context) -> tuple[str, ...]:
        found = []
        if context.review["summary"]["provisional"]:
            found.append("PARTIAL_REVIEW")
        if context.review["preset"] == "quick":
            found.append("QUICK_PRESET")  # shallower search, coarser numbers
        return tuple(found)


def mover_chance(position: dict, side: str) -> float | None:
    value = scoring.white_chance(Eval(**position))
    return None if value is None else value if side == "white" else 100 - value


def _round(value: float | None, digits: int = 1) -> float | None:
    return None if value is None else round(value, digits)


class CentipawnLoss(_Stored):
    metadata = ToolMetadata(id="centipawn-loss", version="1", priority="P0", scope=("game", "move"),
                            algorithm="Root centipawn loss of each move against the best move searched at the same depth. "
                                      "Centipawns are compared only with centipawns, mate changes are counted apart.")

    def run(self, request, context):
        rows = self.rows(request, context)
        if request.ply:
            row = rows[0]
            return ToolResult(status="completed" if row["lossCp"] is not None else "partial", coverage=self.coverage(context), evidence=self.evidence(context, rows),
                              metrics=(Metric(name="loss", value=row["lossCp"], unit="cp"),),
                              data=dict(ply=row["ply"], san=row["san"], best=(row.get("best") or {}).get("san"), mate=_mate(row)),
                              reason=None if row["lossCp"] is not None else "NOT_CENTIPAWNS", warnings=self.warnings(context))
        sides, worst = {}, []
        for side in SIDES:
            mine = [r for r in rows if r["side"] == side]
            losses = [r["lossCp"] for r in mine if r["lossCp"] is not None]
            sides[side] = dict(acpl=_round(fmean(losses)) if losses else None, moves=len(mine), measured=len(losses), mateChanges=sum(_mate(r) is not None for r in mine),
                               phases={p: _round(fmean(v)) if (v := [r["lossCp"] for r in mine if r["phase"] == p and r["lossCp"] is not None]) else None
                                       for p in ("opening", "middlegame", "endgame")},
                               buckets=[dict(low=low, high=high, count=sum(low <= v and (high is None or v < high) for v in losses)) for low, high in BUCKETS])
        worst = sorted((r for r in rows if r["lossCp"]), key=lambda r: -r["lossCp"])[:5]
        metrics = tuple(Metric(name=f"acpl.{side}", value=sides[side]["acpl"], unit="cp") for side in SIDES)
        return ToolResult(status="completed", metrics=metrics, coverage=self.coverage(context), evidence=self.evidence(context, worst), warnings=self.warnings(context),
                          data=dict(sides=sides, worst=[dict(ply=r["ply"], side=r["side"], san=r["san"], loss=r["lossCp"], best=(r.get("best") or {}).get("san")) for r in worst]))


def _mate(row: dict) -> str | None:
    """A mate that appeared or went away with this move, from the mover's point of view."""
    before, after = row["positionBefore"], row["positionAfter"]
    mine = lambda p: p["kind"] == "mate" and (p["mateWhite"] > 0) == (row["side"] == "white")
    theirs = lambda p: p["kind"] == "mate" and (p["mateWhite"] > 0) != (row["side"] == "white")
    if mine(before) and not mine(after) and not (after["kind"] == "terminal"):
        return "lost-own-mate"
    if theirs(after) and not theirs(before):
        return "allowed-mate"
    return None


class WinChance(_Stored):
    metadata = ToolMetadata(id="win-chance", version="1", priority="P0", scope=("game", "move"),
                            algorithm="Lichess logistic curve 100 / (1 + exp(-0.00368208 cp)), centipawns clamped to ±1000. "
                                      "A model estimate for this position, not the real odds of these players.")

    def run(self, request, context):
        rows = self.rows(request, context)
        moves = [dict(ply=r["ply"], side=r["side"], san=r["san"], before=_round(mover_chance(r["positionBefore"], r["side"])),
                      after=_round(mover_chance(r["positionAfter"], r["side"])), loss=_round(r["lossWinPct"])) for r in rows]
        if request.ply:
            move = moves[0]
            return ToolResult(status="completed" if move["loss"] is not None else "partial", data=move, coverage=self.coverage(context),
                              evidence=self.evidence(context, rows), warnings=self.warnings(context),
                              metrics=(Metric(name="before", value=move["before"], unit="percent"), Metric(name="after", value=move["after"], unit="percent"),
                                       Metric(name="loss", value=move["loss"], unit="percent")))
        white = [dict(ply=0, value=_round(scoring.white_chance(Eval(**rows[0]["positionBefore"]))))] if rows else []
        white += [dict(ply=r["ply"], value=_round(scoring.white_chance(Eval(**r["positionAfter"])))) for r in rows]
        drops = sorted((m for m in moves if m["loss"]), key=lambda m: -m["loss"])[:5]
        return ToolResult(status="completed", coverage=self.coverage(context), warnings=self.warnings(context), evidence=self.evidence(context, [r for r in rows if r["ply"] in {d["ply"] for d in drops}]),
                          metrics=tuple(Metric(name=f"biggestDrop.{side}", value=max((m["loss"] or 0 for m in moves if m["side"] == side), default=None), unit="percent") for side in SIDES),
                          data=dict(white=white, drops=drops))


class Accuracy(_Stored):
    metadata = ToolMetadata(id="accuracy", version="1", priority="P0", scope=("game",),
                            algorithm=f"{scoring.ACCURACY_ALGORITHM}: move accuracy from the drop in winning chance, game score as a power mean, "
                                      "fitted to Chess.com's published game accuracies. See docs/analysis/accuracy-fit.md.")

    def run(self, request, context):
        summary, rows = context.review["summary"], self.rows(request, context)
        sides = {side: dict(accuracy=_round(summary[side]["accuracy"]), phases={p: _round(v) for p, v in summary[side]["phases"].items()},
                            moves=summary[side]["moves"], scored=sum(r["accuracy"] is not None for r in rows if r["side"] == side),
                            spread=[dict(low=low, count=sum(low <= (r["accuracy"] or 0) < low + 10 or (low == 90 and r["accuracy"] == 100)
                                                            for r in rows if r["side"] == side and r["accuracy"] is not None)) for low in range(0, 100, 10)])
                 for side in SIDES}
        return ToolResult(status="partial" if summary["provisional"] else "completed", coverage=self.coverage(context), warnings=self.warnings(context),
                          metrics=tuple(Metric(name=f"accuracy.{side}", value=sides[side]["accuracy"], unit="percent") for side in SIDES),
                          data=dict(sides=sides, algorithm=context.review["versions"].get("accuracy")))


class CandidateLines(_Stored):
    metadata = ToolMetadata(id="candidate-lines", version="1", priority="P0", scope=("move", "game"),
                            algorithm="The MultiPV lines the review searched, with the played move added when it was outside them. "
                                      "Ranks and gaps depend on depth, so the depth is shown with every line.")

    def run(self, request, context):
        rows = self.rows(request, context)
        if request.ply:
            row = rows[0]
            best = mover_chance(row["candidates"][0]["eval"], row["side"]) if row["candidates"] else None
            lines = [dict(rank=c["rank"], san=c["san"], uci=c["uci"], eval=c["eval"], pvSan=c["pvSan"][:12], played=c["uci"] == row["uci"],
                          gap=_round(None if best is None or (v := mover_chance(c["eval"], row["side"])) is None else best - v)) for c in row["candidates"]]
            played = next((l for l in lines if l["played"]), None)
            if played is None:
                p = row["played"]
                v = mover_chance(p["eval"], row["side"])
                played = dict(rank=None, san=p["san"], uci=p["uci"], eval=p["eval"], pvSan=p.get("pvSan", [])[:12], played=True,
                              gap=_round(None if best is None or v is None else best - v))
            return ToolResult(status="completed" if lines else "partial", coverage=self.coverage(context), evidence=self.evidence(context, rows), warnings=self.warnings(context),
                              metrics=(Metric(name="playedRank", value=played["rank"], unit="rank"), Metric(name="lines", value=len(lines), unit="count")),
                              data=dict(ply=row["ply"], side=row["side"], fen=row["fenBefore"], lines=lines, played=played, depth=row["positionBefore"].get("depth"),
                                        multipv=context.review["profile"].get("multipv")))
        ranks = {side: {} for side in SIDES}
        for row in rows:
            rank = next((c["rank"] for c in row["candidates"] if c["uci"] == row["uci"]), None)
            name = "outside" if rank is None else str(rank)
            ranks[row["side"]][name] = ranks[row["side"]].get(name, 0) + 1
        return ToolResult(status="completed", coverage=self.coverage(context), warnings=self.warnings(context), data=dict(ranks=ranks, multipv=context.review["profile"].get("multipv")),
                          metrics=tuple(Metric(name=f"topMove.{side}", value=ranks[side].get("1", 0), unit="count") for side in SIDES))


class CriticalMoments(_Stored):
    metadata = ToolMetadata(id="critical-moments", version="2", priority="P0", scope=("game",), settings=dict(limit=5, threshold=10.0),
                            algorithm="Moves ranked by their drop in winning chance. A mate that appears or is lost always counts, whatever its drop. Moves within two half-moves of each other "
                                      "form one moment, so a mistake and its punishment are not counted twice. A missed chance is a big drop right after "
                                      "an opponent's mistake.")

    def validate(self, settings: dict) -> None:
        bounded(settings, "limit", 1, 200)
        bounded(settings, "threshold", 0, 100, whole=False)

    def run(self, request, context):
        rows, limit, threshold = self.rows(request, context), int(context.settings["limit"]), float(context.settings["threshold"])
        loss = {r["ply"]: r for r in rows}
        marked = [r for r in rows if (r["lossWinPct"] or 0) >= threshold or _mate(r)]
        groups: list[list[dict]] = []
        for row in marked:  # in game order
            if groups and row["ply"] - groups[-1][-1]["ply"] <= 2:
                groups[-1].append(row)
            else:
                groups.append([row])
        moments = []
        for group in groups:
            worst = max(group, key=lambda r: (_mate(r) is not None, r["lossWinPct"] or 0))
            # A drop right after the opponent's own drop in the same moment: the gift was not taken.
            missed = next((r for r in group if (p := loss.get(r["ply"] - 1)) in group and p["side"] != r["side"]), None)
            moments.append(dict(ply=worst["ply"], side=worst["side"], san=worst["san"], best=(worst.get("best") or {}).get("san"), drop=_round(worst["lossWinPct"]),
                                mate=_mate(worst), kind="mate" if _mate(worst) else "missed-chance" if missed else "mistake", plies=[r["ply"] for r in group],
                                missedPly=missed["ply"] if missed else None,
                                before=_round(mover_chance(worst["positionBefore"], worst["side"])), after=_round(mover_chance(worst["positionAfter"], worst["side"]))))
        moments.sort(key=lambda m: -(m["drop"] or 0))  # a missed mate that stays winning is not worse than a lost game
        chosen = moments[:limit]
        return ToolResult(status="completed", coverage=self.coverage(context), warnings=self.warnings(context), evidence=self.evidence(context, [loss[m["ply"]] for m in chosen]),
                          metrics=(Metric(name="moments", value=len(moments), unit="count"),), data=dict(moments=chosen, threshold=threshold))


class ExpectedPoints(_Stored):
    metadata = ToolMetadata(id="expected-points", version="2", priority="P0", scope=("game", "move"),
                            algorithm="Stockfish WDL per mille, normalised to sum 1000, as wins + draws / 2 from the mover's point of view. "
                                      "`before` is the engine's best move and `after` the played move, both from the review's search of the "
                                      "position before the move, so a later search cannot charge a loss to the best move. "
                                      "Not the rating-dependent model of Chess.com. Without WDL for both moves the tool is unavailable.")

    def run(self, request, context):
        rows = self.rows(request, context)

        def points(line, side):
            wdl = ((line or {}).get("eval") or {}).get("wdl")
            return None if not wdl else _points(wdl, side)
        moves = []
        for r in rows:
            best, played = r.get("best") or {}, r.get("played") or {}
            same = best.get("uci") is not None and best.get("uci") == played.get("uci")
            before = points(best, r["side"])
            moves.append(dict(ply=r["ply"], side=r["side"], san=r["san"], before=before, after=before if same else points(played, r["side"])))
        measured = [m for m in moves if m["before"] is not None and m["after"] is not None]
        if not measured:
            return ToolResult(status="unavailable", reason="NO_WDL", warnings=("REVIEW_WITHOUT_WDL",))
        for move in measured:
            move["loss"] = round(max(0.0, move["before"] - move["after"]), 3)
        if request.ply:
            move = measured[0]
            return ToolResult(status="completed", data=move, coverage=self.coverage(context), evidence=self.evidence(context, rows),
                              metrics=(Metric(name="before", value=move["before"], unit="points"), Metric(name="after", value=move["after"], unit="points"),
                                       Metric(name="loss", value=move["loss"], unit="points")))
        total = {side: round(sum(m["loss"] for m in measured if m["side"] == side), 3) for side in SIDES}
        return ToolResult(status="completed" if len(measured) == len(moves) else "partial", coverage=dict(self.coverage(context), withWdl=len(measured)),
                          metrics=tuple(Metric(name=f"lost.{side}", value=total[side], unit="points") for side in SIDES), data=dict(moves=measured, lost=total))


def _points(wdl: list[int], side: str) -> float | None:
    """WDL from White's point of view, in per mille, to expected points of the mover."""
    total = sum(wdl)
    if len(wdl) != 3 or total <= 0 or min(wdl) < 0:
        return None
    win, draw, loss = (w / total for w in wdl)
    return round(win + draw / 2 if side == "white" else loss + draw / 2, 4)


TOOLS = (CentipawnLoss, WinChance, Accuracy, CandidateLines, CriticalMoments, ExpectedPoints)
