"""calibration_v1: an empirical estimate of performance from review measures, and the workflow that validates it.

Nothing here turns accuracy into Elo by a formula. A model is fitted on labelled examples (the rating of the side that
played, from a licensed source), split by player and by date so no player or later game leaks into the fit, and kept
only when it beats the naive baseline (the median rating) on the held-out games. Without such a model file the lab
shows no number. See docs/analysis/calibration.md.
"""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
import math
from pathlib import Path
from statistics import median
import time

VERSION = "calibration_v1"
FEATURES = ("accuracy", "acpl", "errorRate", "blunderRate")
MIN_MOVES = 15          # own moves; shorter games say too little
MIN_TRAIN, MIN_TEST = 200, 50
RIDGE = 1.0
BAND = 25               # the range is rounded outwards to this


def features(side: dict) -> dict | None:
    """The model inputs from one side of a review summary, or None when a part is missing."""
    moves = side.get("moves") or 0
    counts = side.get("counts") or {}
    if side.get("accuracy") is None or side.get("acpl") is None or not moves:
        return None
    errors = sum(counts.get(c, 0) for c in ("inaccuracy", "mistake", "miss", "blunder"))
    return dict(accuracy=float(side["accuracy"]), acpl=float(min(side["acpl"], 300.0)), errorRate=errors / moves, blunderRate=counts.get("blunder", 0) / moves)


def outside(example: dict) -> str | None:
    """Why an example cannot be used at all, before any model."""
    if (example.get("moves") or 0) < MIN_MOVES:
        return "TOO_SHORT"
    if any(example.get(name) is None for name in FEATURES):
        return "MISSING_INPUTS"
    return None


def held_out(player: str, share: float) -> bool:
    """A fixed share of players, chosen by a hash of the name, so the choice never depends on the data."""
    return hashlib.sha256(player.encode()).digest()[0] < 256 * share


def split(examples: list[dict], share: float = 0.3) -> tuple[list[dict], list[dict], dict]:
    """Test: the held-out players' games from the latest `share` of dates. Fit: the other players' earlier games.
    Their remaining games are dropped, so no player and no later game reaches the fit."""
    ordered = sorted(examples, key=lambda e: (e["date"], e["player"]))
    cut = ordered[int(len(ordered) * (1 - share))]["date"] if ordered else 0
    test = [e for e in ordered if e["date"] >= cut and held_out(e["player"], share)]
    train = [e for e in ordered if e["date"] < cut and not held_out(e["player"], share)]
    return train, test, dict(cutoff=cut, testPlayers=len({e["player"] for e in test}), dropped=len(ordered) - len(train) - len(test))


def _solve(a: list[list[float]], b: list[float]) -> list[float]:
    """Gaussian elimination with partial pivoting, for the few normal equations of a ridge fit."""
    n = len(b)
    m = [row[:] + [b[i]] for i, row in enumerate(a)]
    for col in range(n):
        pivot = max(range(col, n), key=lambda r: abs(m[r][col]))
        m[col], m[pivot] = m[pivot], m[col]
        for r in range(n):
            if r != col and m[col][col]:
                f = m[r][col] / m[col][col]
                m[r] = [x - f * y for x, y in zip(m[r], m[col])]
    return [m[i][n] / m[i][i] for i in range(n)]


@dataclass(frozen=True)
class Fit:
    means: dict
    scales: dict
    weights: dict
    intercept: float

    def predict(self, x: dict) -> float:
        return self.intercept + sum(self.weights[f] * (x[f] - self.means[f]) / self.scales[f] for f in FEATURES)


def fit(train: list[dict], ridge: float = RIDGE) -> Fit:
    """Ridge regression on standardised features. The intercept is not shrunk."""
    means = {f: sum(e[f] for e in train) / len(train) for f in FEATURES}
    scales = {f: math.sqrt(sum((e[f] - means[f]) ** 2 for e in train) / len(train)) or 1.0 for f in FEATURES}
    rows = [[(e[f] - means[f]) / scales[f] for f in FEATURES] for e in train]
    centre = sum(e["rating"] for e in train) / len(train)
    y = [e["rating"] - centre for e in train]
    k = len(FEATURES)
    a = [[sum(r[i] * r[j] for r in rows) + (ridge * len(train) if i == j else 0.0) for j in range(k)] for i in range(k)]
    b = [sum(r[i] * t for r, t in zip(rows, y)) for i in range(k)]
    w = _solve(a, b)
    return Fit(means=means, scales=scales, weights=dict(zip(FEATURES, w)), intercept=centre)


def _quantile(values: list[float], q: float) -> float:
    ordered = sorted(values)
    position = (len(ordered) - 1) * q
    low, high = math.floor(position), math.ceil(position)
    return ordered[low] + (ordered[high] - ordered[low]) * (position - low)


def train(examples: list[dict], dataset: dict, share: float = 0.3) -> dict:
    """The whole workflow. Returns a model card; `validated` is true only when the model beats the baseline."""
    usable, rejected = [], {}
    for e in examples:
        if reason := outside(e):
            rejected[reason] = rejected.get(reason, 0) + 1
        else:
            usable.append(e)
    train_set, test_set, split_info = split(usable, share)
    card = dict(version=VERSION, created=int(time.time()), dataset=dataset, features=list(FEATURES), minMoves=MIN_MOVES,
                preprocessing="acpl capped at 300; error and blunder counts per own move; games under 15 own moves left out",
                examples=len(examples), rejected=rejected, split=dict(**split_info, train=len(train_set), test=len(test_set), by="date and player"))
    if len(train_set) < MIN_TRAIN or len(test_set) < MIN_TEST:
        return dict(card, validated=False, reason="TOO_FEW_EXAMPLES")
    model = fit(train_set)
    baseline = median(e["rating"] for e in train_set)
    residuals = [e["rating"] - model.predict(e) for e in test_set]
    mae = sum(abs(r) for r in residuals) / len(residuals)
    naive = sum(abs(e["rating"] - baseline) for e in test_set) / len(test_set)
    card.update(model=dict(means=model.means, scales=model.scales, weights=model.weights, intercept=model.intercept, ridge=RIDGE),
                baseline=dict(median=baseline, mae=round(naive, 1)),
                validation=dict(mae=round(mae, 1), interval=dict(low=round(_quantile(residuals, 0.1), 1), high=round(_quantile(residuals, 0.9), 1), coverage=0.8)),
                ranges={f: [min(e[f] for e in train_set), max(e[f] for e in train_set)] for f in FEATURES},
                ratings=[min(e["rating"] for e in train_set), max(e["rating"] for e in train_set)],
                timeClasses=sorted({e.get("timeClass") for e in train_set if e.get("timeClass")}))
    if mae >= naive:
        return dict(card, validated=False, reason="NOT_BETTER_THAN_BASELINE")
    return dict(card, validated=True, reason=None)


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


class Model:
    """A validated model card loaded from disk. It answers for one side of one review, or says why not."""

    def __init__(self, card: dict):
        if not card.get("validated") or card.get("version") != VERSION:
            raise ValueError("not a validated calibration_v1 model")
        self.card = card
        m = card["model"]
        self.fit = Fit(means=m["means"], scales=m["scales"], weights=m["weights"], intercept=m["intercept"])
        self.version = f"{VERSION}:{card['dataset'].get('name', 'unknown')}@{card['dataset'].get('revision', '?')}"

    @classmethod
    def load(cls, path: Path) -> "Model":
        return cls(json.loads(path.read_text()))

    def estimate(self, side: dict, time_class: str | None = None) -> dict:
        x = features(side)
        if x is None or (side.get("moves") or 0) < self.card["minMoves"]:
            return dict(available=False, reason="OUT_OF_DISTRIBUTION", low=None, high=None, sampleSize=None)
        if time_class and self.card["timeClasses"] and time_class not in self.card["timeClasses"]:
            return dict(available=False, reason="OUT_OF_DISTRIBUTION", low=None, high=None, sampleSize=None)
        if any(not lo <= x[f] <= hi for f, (lo, hi) in self.card["ranges"].items()):
            return dict(available=False, reason="OUT_OF_DISTRIBUTION", low=None, high=None, sampleSize=None)
        centre = self.fit.predict(x)
        interval = self.card["validation"]["interval"]
        low = math.floor((centre + interval["low"]) / BAND) * BAND
        high = math.ceil((centre + interval["high"]) / BAND) * BAND
        return dict(available=True, reason=None, low=int(low), high=int(high), sampleSize=self.card["split"]["train"])


def export(factory) -> list[dict]:
    """Examples from the completed, complete reviews in a lab database, one per rated side, newest review per game.
    Player names are replaced by a hash. The rating label is the one the game file gives for that side."""
    from sqlalchemy import select
    from ..db.models import AnalysisRun, Game
    out, seen = [], set()
    with factory() as db:
        found = db.execute(select(AnalysisRun, Game).join(Game, Game.id == AnalysisRun.game_id).where(AnalysisRun.status == "completed")
                           .order_by(AnalysisRun.finished_at.desc()))
        for run, game in found:
            if game.id in seen or not run.summary_json or run.summary_json.get("provisional"):
                continue
            seen.add(game.id)
            for side, name, rating in (("white", game.white_name, game.white_rating), ("black", game.black_name, game.black_rating)):
                if rating and (x := features(run.summary_json[side])):
                    out.append(dict(player=hashlib.sha256((name or "").lower().encode()).hexdigest()[:16], date=game.end_time_utc or 0, rating=rating,
                                    timeClass=game.time_class, moves=run.summary_json[side]["moves"], scoring=run.versions_json.get("scoring"), **x))
    return out


def main(argv: list[str] | None = None) -> int:
    """python -m app.analysis.calibration EXAMPLES.jsonl CARD.json --name NAME --revision REV --license LICENSE
    python -m app.analysis.calibration --export EXAMPLES.jsonl   (from the lab database in CHESS_LAB_DB)"""
    import argparse, sys
    argv = sys.argv[1:] if argv is None else argv
    if argv[:1] == ["--export"]:
        from .. import db
        from ..settings import settings
        rows = export(db.sessions(db.connect(settings().database)))
        Path(argv[1]).write_text("".join(json.dumps(r) + "\n" for r in rows))
        print(f"{len(rows)} examples written")
        return 0
    parser = argparse.ArgumentParser(description="Fit and validate a performance model. Writes the model card, validated or not.")
    parser.add_argument("examples", type=Path)
    parser.add_argument("card", type=Path)
    parser.add_argument("--name", required=True)
    parser.add_argument("--revision", required=True)
    parser.add_argument("--license", required=True)
    parser.add_argument("--engine", default="", help="engine and review settings the examples were made with")
    args = parser.parse_args(argv)
    examples = [json.loads(line) for line in args.examples.read_text().splitlines() if line.strip()]
    card = train(examples, dict(name=args.name, revision=args.revision, license=args.license, engine=args.engine, sha256=digest(args.examples)))
    args.card.write_text(json.dumps(card, indent=2))
    print(f"validated={card['validated']} reason={card['reason']} train={card['split']['train']} test={card['split']['test']}"
          + (f" mae={card['validation']['mae']} baseline={card['baseline']['mae']}" if "validation" in card else ""))
    return 0 if card["validated"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
