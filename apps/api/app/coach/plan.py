"""The study plan: plain arithmetic over the player's own completed reviews. No model writes these numbers.

Recurring weaknesses are named only with at least `minimum` reviewed games; below that the plan says the sample is
limited and lists nothing as recurring. Nothing here estimates or promises a rating.
"""
from __future__ import annotations

from collections import Counter, defaultdict
from statistics import fmean

import chess
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..db.models import AnalysisRun, Game, Move, MoveAnalysis, PlayerGame, TrainingAttempt, TrainingItem
from ..tools import tactics as tactic_tool

MISSED = ("mistake", "blunder", "miss")
PHASES = ("opening", "middlegame", "endgame")
LOW_CLOCK_MS = 30_000


def reviewed(db: Session, player_id: int) -> list[tuple[Game, PlayerGame, AnalysisRun]]:
    """The latest complete review of each of the player's games, newest game first."""
    found = db.execute(select(Game, PlayerGame, AnalysisRun).join(PlayerGame, PlayerGame.game_id == Game.id)
                       .join(AnalysisRun, AnalysisRun.game_id == Game.id)
                       .where(PlayerGame.player_id == player_id, AnalysisRun.status == "completed")
                       .order_by(Game.end_time_utc.desc(), Game.id, AnalysisRun.finished_at.desc()))
    seen, out = set(), []
    for game, link, run in found:
        if game.id in seen or run.summary_json.get("provisional"):
            continue
        seen.add(game.id)
        out.append((game, link, run))
    return out


def ensure_moves(factory, player_id: int) -> None:
    """Moves are stored when a game is first opened; a review alone does not store them. The plan needs them."""
    from ..services import games as stored
    with factory() as db:
        ids = [game.id for game, _, _ in reviewed(db, player_id)]
    for game_id in ids:
        stored.moves(factory, game_id)


def _r(value: float | None, digits: int = 1) -> float | None:
    return None if value is None else round(value, digits)


def study(db: Session, player_id: int, minimum: int = 5, profile: str = "local") -> dict:
    games = reviewed(db, player_id)
    stored = db.scalar(select(func.count()).select_from(PlayerGame).where(PlayerGame.player_id == player_id)) or 0
    runs = {run.id: (game, link) for game, link, run in games}
    phase_values: dict[str, list[float]] = defaultdict(list)
    for game, link, run in games:
        for phase, value in ((run.summary_json.get(link.player_color) or {}).get("phases") or {}).items():
            if value is not None:
                phase_values[phase].append(value)
    rows = []
    if runs:
        rows = list(db.execute(select(MoveAnalysis, Move).join(AnalysisRun, AnalysisRun.id == MoveAnalysis.run_id)
                               .join(Move, (Move.game_id == AnalysisRun.game_id) & (Move.ply == MoveAnalysis.ply)).where(MoveAnalysis.run_id.in_(list(runs)))))
    mine = [(r, m) for r, m in rows if m.side == runs[r.run_id][1].player_color]
    missed = [(r, m) for r, m in mine if r.category in MISSED]
    categories = Counter(r.category for r, _ in mine if r.category in ("inaccuracy", *MISSED))
    by_phase = Counter(r.phase for r, _ in missed)
    motifs: Counter[str] = Counter()
    motif_games: dict[str, set[str]] = defaultdict(set)
    for r, m in missed:
        best = (r.best_json or {}).get("uci")
        if best:
            for motif in {f["motif"] for f in tactic_tool.detect(chess.Board(m.before_fen), chess.Move.from_uci(best))}:
                motifs[motif] += 1
                motif_games[motif].add(m.game_id)
    low_clock = [(r, m) for r, m in missed if m.clock_ms is not None and m.clock_ms < LOW_CLOCK_MS]
    enough = len(games) >= minimum
    count = len(games)
    phases = {p: _r(fmean(phase_values[p])) if phase_values[p] else None for p in PHASES}
    weaknesses: list[dict] = []
    if enough:
        rated = [(p, v) for p, v in phases.items() if v is not None and len(phase_values[p]) >= minimum]
        if rated:
            phase, value = min(rated, key=lambda pv: pv[1])
            weaknesses.append(dict(kind="phase", detail=phase, value=value, games=len(phase_values[phase]), severity=100 - value))
        if count and categories["blunder"] / count >= 0.5:
            weaknesses.append(dict(kind="blunders", value=_r(categories["blunder"] / count), games=count, severity=40 * categories["blunder"] / count))
        if motifs:
            motif, n = motifs.most_common(1)[0]
            if n >= 2:
                weaknesses.append(dict(kind="motif", detail=motif, value=n, games=len(motif_games[motif]), severity=10 * n / count * 3))
        if len(low_clock) >= 2:
            weaknesses.append(dict(kind="clock", value=len(low_clock), games=len({m.game_id for _, m in low_clock}), severity=10 * len(low_clock) / count * 3))
        weaknesses.sort(key=lambda w: -w["severity"])
        weaknesses = [{k: v for k, v in w.items() if k != "severity"} for w in weaknesses[:3]]
    items = list(db.scalars(select(TrainingItem).where(TrainingItem.player_id == player_id, TrainingItem.profile == profile)))
    attempts = db.scalar(select(func.count()).select_from(TrainingAttempt).where(TrainingAttempt.item_id.in_([i.id for i in items]))) if items else 0
    ends = [g.end_time_utc for g, _, _ in games if g.end_time_utc]
    accuracies = [(g.end_time_utc or 0, (run.summary_json.get(link.player_color) or {}).get("accuracy")) for g, link, run in games]
    accuracies = [a for _, a in sorted(accuracies) if a is not None]
    half = len(accuracies) // 2
    progress = dict(earlier=_r(fmean(accuracies[:half])), later=_r(fmean(accuracies[half:])), games=len(accuracies)) if half >= 2 else None
    days = _week(weaknesses)
    return dict(
        sample=dict(reviewed=count, stored=stored, enough=enough, minimum=minimum, first=min(ends) if ends else None, last=max(ends) if ends else None),
        phases=phases,
        mistakes=dict(perGame=_r(len(missed) / count) if count else None, byPhase={p: by_phase[p] for p in PHASES if by_phase[p]},
                      categories={c: categories[c] for c in ("inaccuracy", *MISSED) if categories[c]}),
        weaknesses=weaknesses,
        practice=dict(items=len(items), solved=sum(i.state == "solved" for i in items), attempts=attempts or 0,
                      due=sum(i.state in ("new", "tried") for i in items)),
        days=days, progress=progress)


def _week(weaknesses: list[dict]) -> list[dict]:
    """Seven days. Each day names one focus and one task; the weakest point comes first and comes back on day five."""
    focus = [w["kind"] + (f":{w['detail']}" if w.get("detail") else "") for w in weaknesses] or ["review"]
    plan = []
    for day in range(1, 8):
        if day == 7:
            plan.append(dict(day=day, focus="review", task="replay"))
        elif day == 5:
            plan.append(dict(day=day, focus=focus[0], task="practice"))
        else:
            f = focus[(day - 1) % len(focus)]
            plan.append(dict(day=day, focus=f, task="practice" if day % 2 else "replay"))
    return plan
