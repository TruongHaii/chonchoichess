"""P0 tools over time: the clock of one game, and the trends of a player's reviewed games.

Think time is computed only when the clocks and the time control allow it. Trends use one compatible set of review
versions and say how the reviewed games were chosen, because they are rarely a random sample of all games.
"""
from __future__ import annotations

import math
import re
from statistics import fmean, median

from ..errors import AppError
from .base import bounded, Availability, Evidence, Metric, ToolMetadata, ToolResult
from .metrics import SIDES, mover_chance

DAYS = {"from": "", "to": "", "tz": ""}  # local days of a range, turned into moments here

ERRORS = ("inaccuracy", "mistake", "miss", "blunder")


def control(text: str | None) -> dict | None:
    """'180', '180+2' and Chess.com's '1/86400' (one move per day). None when it cannot be read."""
    if not text:
        return None
    if match := re.fullmatch(r"(\d+)(?:\+(\d+))?", text):
        return dict(kind="clock", base=int(match[1]), increment=int(match[2] or 0))
    if match := re.fullmatch(r"1/(\d+)", text):
        return dict(kind="correspondence", seconds=int(match[1]))
    return None


class TimeManagement:
    metadata = ToolMetadata(id="time-management", version="2", priority="P0", scope=("game",), needs_review=False, uses_review=True,
                            settings=dict(pressureShare=0.1, pressureSeconds=10, important=10.0),
                            algorithm="Think time = own clock before the move + increment - clock after it, from the %clk comments, which include the "
                                      "increment. Time pressure: before the move, less than 10 % of the base time or 10 s, whichever is larger. Error rates "
                                      "under pressure compare counts, a correlation and not a cause. Important position (needs a review): the engine's best "
                                      "move is at least 10 points of winning chance better than its second line, so the choice mattered.")

    def availability(self, runtime: dict) -> Availability:
        return Availability(available=True)

    def validate(self, settings: dict) -> None:
        bounded(settings, "pressureShare", 0, 1, whole=False)
        bounded(settings, "pressureSeconds", 0, 3600)
        bounded(settings, "important", 0, 100, whole=False)

    def run(self, request, context):
        tc = control(context.game.get("timeControl"))
        if tc is None:
            return ToolResult(status="unavailable", reason="NO_TIME_CONTROL")
        if tc["kind"] == "correspondence":
            return ToolResult(status="unavailable", reason="CORRESPONDENCE")
        clocks = [m["clockMs"] for m in context.moves]
        if not any(c is not None for c in clocks):
            return ToolResult(status="unavailable", reason="NO_CLOCKS")
        base, inc = tc["base"] * 1000, tc["increment"] * 1000
        limit = max(base * context.settings["pressureShare"], context.settings["pressureSeconds"] * 1000)
        rows = {r["ply"]: r for r in context.review["rows"]} if context.review else {}
        moves, missing = [], 0
        for move in context.moves:
            before = base if move["ply"] <= 2 else clocks[move["ply"] - 3]
            after = clocks[move["ply"] - 1]
            if before is None or after is None:
                missing += 1
                continue
            think = max(0, before + inc - after)
            review = rows.get(move["ply"])
            moves.append(dict(ply=move["ply"], side=move["side"], san=move["san"], think=round(think / 1000, 1), left=round(after / 1000, 1),
                              pressure=before < limit, error=review["classification"] in ERRORS if review and review["classification"] else None,
                              drop=review["lossWinPct"] if review else None, important=_important(review, context.settings["important"])))
        sides = {}
        for side in SIDES:
            mine = [m for m in moves if m["side"] == side]
            under = [m for m in mine if m["pressure"]]
            rate = lambda group: None if not group or any(m["error"] is None for m in group) else round(sum(m["error"] for m in group) / len(group), 3)
            sides[side] = dict(moves=len(mine), used=round(sum(m["think"] for m in mine), 1), average=round(fmean([m["think"] for m in mine]), 1) if mine else None,
                               median=round(median([m["think"] for m in mine]), 1) if mine else None, pressureMoves=len(under),
                               errorRatePressure=rate(under), errorRateCalm=rate([m for m in mine if not m["pressure"]]),
                               **_spent(mine),
                               longest=sorted(mine, key=lambda m: -m["think"])[:3])
        status = "completed" if not missing else "partial"
        warnings = ("CORRELATION_NOT_CAUSE",) + (() if context.review else ("NO_REVIEW_FOR_ERRORS",))
        return ToolResult(status=status, coverage=dict(moves=len(context.moves), withClock=len(moves)), warnings=warnings,
                          metrics=tuple(Metric(name=f"pressureMoves.{side}", value=sides[side]["pressureMoves"], unit="count") for side in SIDES),
                          data=dict(control=tc, pressureBelow=round(limit / 1000, 1), sides=sides, moves=moves))


def _important(review: dict | None, gap: float) -> bool | None:
    """The best line is clearly better than the second one, so this was a position to think about. None without two lines."""
    lines = (review or {}).get("candidates") or []
    if len(lines) < 2:
        return None
    first, second = (mover_chance(c["eval"], review["side"]) for c in lines[:2])
    return None if first is None or second is None else first - second >= gap


def _spent(mine: list[dict]) -> dict:
    """Average think time on important positions and on the others, and the share of time spent on the important ones."""
    known = [m for m in mine if m["important"] is not None]
    key, rest = [m["think"] for m in known if m["important"]], [m["think"] for m in known if not m["important"]]
    total = sum(m["think"] for m in known)
    return dict(importantMoves=len(key), thinkImportant=round(fmean(key), 1) if key else None, thinkOther=round(fmean(rest), 1) if rest else None,
                shareImportant=round(sum(key) / total, 3) if total and known else None)


def _motifs(games: list[dict]) -> dict:
    """Verified tactics the player played and missed, by motif, over the games that have a stored tactics result."""
    played: dict[str, int] = {}
    missed: dict[str, int] = {}
    covered = [g for g in games if g.get("tactics")]
    for g in covered:
        for event in g["tactics"]["events"]:
            if event["side"] != g["color"] or not event["verified"] or event["kind"] not in ("played", "missed"):
                continue
            target = played if event["kind"] == "played" else missed
            for motif in {m["motif"] for m in event["motifs"]}:
                target[motif] = target.get(motif, 0) + 1
    return dict(games=len(covered), played=played, missed=missed)


def edges(s: dict) -> tuple[int, int]:
    """Moments of the range: since and until in Unix seconds, narrowed by the local days from and to (both included) in tz."""
    from datetime import date, timedelta
    from ..services.history import midnight, zone
    low, high = s.get("since", 0), s.get("until", 0)
    place = zone(s.get("tz") or "UTC")
    if s.get("from"):
        low = max(low, midnight(date.fromisoformat(s["from"]), place))
    if s.get("to"):
        end = midnight(date.fromisoformat(s["to"]) + timedelta(days=1), place)
        high = min(high, end) if high else end
    return low, high


def within(s: dict, g: dict, bounds: tuple[int, int] | None = None) -> bool:
    """The history range of a player tool: time class, colour, end time and the player's own rating. Zero or empty means no limit."""
    mine = (g.get("ratings") or {}).get(g["color"])
    end = g["endTime"] or 0
    low, high = bounds or edges(s)
    return ((s.get("timeClass", "all") == "all" or g["timeClass"] == s["timeClass"]) and (s.get("color", "both") == "both" or g["color"] == s["color"])
            and end >= low and (not high or end < high)
            and (not s.get("ratingFrom") or (mine or 0) >= s["ratingFrom"]) and (not s.get("ratingTo") or (mine or 10_000) <= s["ratingTo"]))


def check_range(s: dict) -> None:
    if s.get("timeClass", "all") not in ("all", "bullet", "blitz", "rapid", "daily") or s.get("color", "both") not in ("both", "white", "black"):
        raise ValueError("filter")
    for name, high in (("since", 2**40), ("until", 2**40), ("ratingFrom", 4000), ("ratingTo", 4000)):
        if isinstance(s[name], bool) or not isinstance(s[name], int) or not 0 <= s[name] <= high:
            raise ValueError(name)
    if s["until"] and s["since"] >= s["until"]:
        raise ValueError("until")
    if s["ratingTo"] and s["ratingFrom"] > s["ratingTo"]:
        raise ValueError("ratingTo")
    from datetime import date
    for name in ("from", "to"):
        if s[name] and not (isinstance(s[name], str) and re.fullmatch(r"\d{4}-\d\d-\d\d", s[name])):
            raise ValueError(name)
        try:
            s[name] and date.fromisoformat(s[name])
        except ValueError:
            raise ValueError(name) from None
    if s["from"] and s["to"] and s["from"] > s["to"]:
        raise ValueError("to")
    try:
        edges(s)
    except AppError:
        raise ValueError("tz") from None


def _compatible(history: tuple[dict, ...]) -> tuple[list[dict], int, dict]:
    """Games whose reviews measure the same way. The largest group wins; the rest are counted, not mixed in."""
    groups: dict[tuple, list[dict]] = {}
    for game in history:
        v = game["versions"]
        # The review level too: Quick, Standard and Deep search to different depths and widths.
        groups.setdefault((v.get("scoring"), v.get("accuracy"), v.get("classifier"), game.get("preset")), []).append(game)
    if not groups:
        return [], 0, {}
    key, chosen = max(groups.items(), key=lambda item: len(item[1]))
    return chosen, len(history) - len(chosen), dict(scoring=key[0], accuracy=key[1], classifier=key[2], preset=key[3])


def interval(values: list[float]) -> dict | None:
    """Mean with a normal 95 % interval. Below five values there is no interval."""
    if not values:
        return None
    mean = fmean(values)
    if len(values) < 5:
        return dict(mean=round(mean, 1), low=None, high=None, n=len(values))
    spread = 1.96 * math.sqrt(sum((v - mean) ** 2 for v in values) / (len(values) - 1) / len(values))
    return dict(mean=round(mean, 1), low=round(mean - spread, 1), high=round(mean + spread, 1), n=len(values))


class PerformanceTrends:
    metadata = ToolMetadata(id="performance-trends", version="3", priority="P0", scope=("player",), needs_review=False,
                            settings=dict(timeClass="all", last=0, since=0, until=0, ratingFrom=0, ratingTo=0, **DAYS),
                            algorithm="The player's own side of every completely reviewed game, one review per game, newest first. Only reviews with the same "
                                      "scoring, accuracy and classifier versions and the same review level are compared. Means come with a 95 % interval and the number of games. "
                                      "Motif counts come from tactics results already stored for those reviews; games without one are counted apart.")

    def availability(self, runtime: dict) -> Availability:
        return Availability(available=True)

    def validate(self, settings: dict) -> None:
        check_range(settings)
        bounded(settings, "last", 0, 5000)

    def run(self, request, context):
        s = context.settings
        bounds = edges(s)
        games = [g for g in context.history if within(s, g, bounds)]
        if s["last"]:
            games = games[:int(s["last"])]
        games, excluded, versions = _compatible(tuple(games))
        if not games:
            return ToolResult(status="unavailable", reason="NO_REVIEWED_GAMES", data=dict(population=context.facts))
        rows = []
        for g in games:
            mine = g["summary"][g["color"]]
            opening = g["summary"].get("opening") or {}
            rows.append(dict(gameId=g["gameId"], endTime=g["endTime"], timeClass=g["timeClass"], outcome=g["outcome"], color=g["color"], accuracy=mine["accuracy"],
                             acpl=mine["acpl"], phases=mine["phases"], errors=sum(mine["counts"].get(c, 0) for c in ERRORS), blunders=mine["counts"].get("blunder", 0),
                             moves=mine["moves"], eco=opening.get("eco"), opening=opening.get("name"), preset=g.get("preset")))
        families: dict[str, list[dict]] = {}
        for r in rows:
            families.setdefault(r["opening"].split(":")[0] if r["opening"] else "unknown", []).append(r)
        score = lambda group: round(sum({"win": 1, "draw": .5, "loss": 0}[r["outcome"]] for r in group) / len(group), 3)
        reviewed_outcomes = {o: sum(r["outcome"] == o for r in rows) for o in ("win", "draw", "loss")}
        population = context.facts or {}
        return ToolResult(status="completed", coverage=dict(games=len(rows), excluded=excluded, stored=population.get("games", len(rows))),
                          warnings=(("ANALYZED_GAMES_ONLY",) if population.get("games", 0) > len(rows) else ()) + (("VERSIONS_EXCLUDED",) if excluded else ()),
                          metrics=(Metric(name="accuracy", value=(interval([r["accuracy"] for r in rows if r["accuracy"] is not None]) or {}).get("mean"), unit="percent"),
                                   Metric(name="games", value=len(rows), unit="count")),
                          data=dict(games=rows, versions=versions,
                                    accuracy=interval([r["accuracy"] for r in rows if r["accuracy"] is not None]),
                                    acpl=interval([r["acpl"] for r in rows if r["acpl"] is not None]),
                                    errorsPerGame=interval([float(r["errors"]) for r in rows]),
                                    phases={p: interval([r["phases"][p] for r in rows if r["phases"].get(p) is not None]) for p in ("opening", "middlegame", "endgame")},
                                    openings=sorted(({"family": name, "games": len(group), "score": score(group),
                                                      "accuracy": (interval([r["accuracy"] for r in group if r["accuracy"] is not None]) or {}).get("mean")}
                                                     for name, group in families.items()), key=lambda f: -f["games"]),
                                    selection=dict(reviewed=reviewed_outcomes, all=population.get("outcomes"), stored=population.get("games")),
                                    motifs=_motifs(games)),
                          evidence=tuple(Evidence(run_id=g["reviewId"]) for g in games[:20]))




class TimeUse:
    metadata = ToolMetadata(id="time-use", version="2", priority="P0", scope=("player",), needs_review=False, needs_games=True,
                            settings=dict(timeClass="all", color="both", last=300, minGames=10, since=0, until=0, ratingFrom=0, ratingTo=0, **DAYS),
                            algorithm="Over the player's stored games with clocks, own side only: think time per move (clock before + increment - clock "
                                      "after), share of own moves begun in time pressure (below 10 % of the base or 10 s), share of the base used by move "
                                      "10 and left at the end, and how often a loss came on time. Daily games have no clock and are left out.")

    def availability(self, runtime: dict) -> Availability:
        return Availability(available=True)

    def validate(self, settings: dict) -> None:
        check_range(settings)
        if not 10 <= int(settings["last"]) <= 5000 or not 3 <= int(settings["minGames"]) <= 1000:
            raise ValueError("minimum")

    def run(self, request, context):
        from .style import wilson
        s = context.settings
        bounds = edges(s)
        chosen = [g for g in context.games if within(s, g, bounds)][:int(s["last"])]
        rows, skipped = [], dict(noClock=0, noControl=0)
        for game in chosen:
            tc = control(game.get("timeControl"))
            if tc is None or tc["kind"] != "clock":
                skipped["noControl"] += 1
                continue
            first = 0 if game["color"] == "white" else 1
            clocks = game["clocks"]
            base, inc = tc["base"] * 1000, tc["increment"] * 1000
            limit = max(base * 0.1, 10_000)
            thinks, pressure = [], 0
            for i in range(first, len(clocks), 2):
                before = base if i < 2 else clocks[i - 2]
                if before is None or clocks[i] is None:
                    continue
                thinks.append(max(0, before + inc - clocks[i]) / 1000)
                pressure += before < limit
            if not thinks:
                skipped["noClock"] += 1
                continue
            mine = [c for c in clocks[first::2] if c is not None]
            rows.append(dict(think=fmean(thinks), pressure=pressure / len(thinks), byTen=(base - mine[9]) / base if len(mine) >= 10 and base else None,
                             left=mine[-1] / base if base else None, outcome=game["outcome"], timeout=game["termination"] == "timeout"))
        if len(rows) < int(s["minGames"]):
            return ToolResult(status="unavailable", reason="TOO_FEW_GAMES", data=dict(games=len(rows), minGames=int(s["minGames"]), skipped=skipped))
        losses = [r for r in rows if r["outcome"] == "loss"]
        wins = [r for r in rows if r["outcome"] == "win"]
        return ToolResult(status="completed", coverage=dict(games=len(rows), stored=len(chosen)), warnings=("CORRELATION_NOT_CAUSE",),
                          metrics=(Metric(name="think", value=round(fmean([r["think"] for r in rows]), 1), unit="seconds"),
                                   Metric(name="games", value=len(rows), unit="count")),
                          data=dict(games=len(rows), skipped=skipped, think=interval([r["think"] for r in rows]),
                                    pressure=interval([r["pressure"] * 100 for r in rows]),
                                    usedByTen=interval([r["byTen"] * 100 for r in rows if r["byTen"] is not None]),
                                    leftAtEnd=interval([r["left"] * 100 for r in rows if r["left"] is not None]),
                                    lostOnTime=wilson(sum(r["timeout"] for r in losses), len(losses)),
                                    wonOnTime=wilson(sum(r["timeout"] for r in wins), len(wins))))


TOOLS = (TimeManagement, PerformanceTrends, TimeUse)
