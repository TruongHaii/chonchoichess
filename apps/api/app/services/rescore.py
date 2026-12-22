"""Give finished reviews of an older scoring version the current accuracy, from their stored evaluations, without the engine.

Each recalculated review is a new run beside the old one. The old review, the moves saved from it and the tool results worked
out from it stay as they were; the game shows the newest review, so everything that depends on it is worked out again.
"""
from __future__ import annotations

import time
import uuid

from sqlalchemy import select

from ..analysis import pipeline, scoring
from ..analysis.scoring import Eval
from ..db.models import AnalysisRun, Move
from .jobs import cache_key, from_row, to_row


def rescore(factory) -> int:
    """The number of reviews recalculated. Running it again changes nothing."""
    count = 0
    with factory.begin() as db:
        runs = list(db.scalars(select(AnalysisRun).where(AnalysisRun.status == "completed").order_by(AnalysisRun.created_at)))
        known = {run.cache_key for run in runs}
        for run in runs:
            if run.versions_json.get("scoring") == scoring.VERSION or not run.summary_json:
                continue
            versions = {**run.versions_json, "scoring": scoring.VERSION, "accuracy": scoring.ACCURACY_ALGORITHM}
            key = cache_key(run.game_id, run.input_hash, run.engine_json.get("fingerprint"), run.profile_json, versions)
            if key in known:
                continue
            moves = {m.ply: m for m in db.scalars(select(Move).where(Move.game_id == run.game_id))}
            rows = []
            for stored in run.moves:
                row = from_row(stored, moves[stored.ply])
                loss = scoring.accuracy_loss(Eval(**row["positionBefore"]), Eval(**row["positionAfter"]), row["side"] == "white")
                rows.append({**row, "accuracy": scoring.move_accuracy(loss)})
            summary = pipeline.summarize(rows, run.total, run.summary_json["opening"], run.summary_json["phases"])
            now = int(time.time())
            copy = AnalysisRun(id=uuid.uuid4().hex, game_id=run.game_id, status="completed", preset=run.preset, engine_json=run.engine_json,
                               profile_json=run.profile_json, versions_json=versions, input_hash=run.input_hash, cache_key=key, progress=run.progress,
                               total=run.total, created_at=now, started_at=now, finished_at=now, error_code=None, summary_json=summary)
            db.add(copy)
            db.flush()
            db.add_all(to_row(copy.id, row) for row in rows)
            known.add(key)
            count += 1
    return count
