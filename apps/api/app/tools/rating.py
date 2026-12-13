"""P1 estimated performance from a validated calibration model, read at the time of asking so a model added later
also answers for older reviews. Unavailable without a model; never a formula on accuracy."""
from __future__ import annotations

from ..analysis import performance
from .base import Availability, Metric, ToolMetadata, ToolResult
from .metrics import SIDES


class PerformanceRating:
    metadata = ToolMetadata(id="performance-rating", version="1", priority="P1", scope=("game",),
                            algorithm="calibration_v1: ridge regression from accuracy, centipawn loss, error and blunder rates to the rating of "
                                      "labelled games, split by player and date, kept only when it beats the median rating. The range is the 10-90 % "
                                      "residuals of the held-out games. Estimated performance, experimental: not an official rating.")

    def availability(self, runtime: dict) -> Availability:
        if performance.installed() is None:
            return Availability(available=False, reason="NO_CALIBRATED_MODEL", setup="docs/analysis/calibration.md")
        return Availability(available=True)

    def validate(self, settings: dict) -> None:
        pass

    def run(self, request, context):
        summary = context.review["summary"]
        if summary.get("provisional"):
            return ToolResult(status="unavailable", reason="PROVISIONAL_REVIEW")
        sides = {side: performance.estimate(summary[side], context.game.get("timeClass")) for side in SIDES}
        model = performance.installed()
        status = "completed" if all(s["available"] for s in sides.values()) else "partial" if any(s["available"] for s in sides.values()) else "unavailable"
        return ToolResult(status=status, reason=None if status != "unavailable" else sides["white"]["reason"], warnings=("EXPERIMENTAL_ESTIMATE",),
                          metrics=tuple(Metric(name=f"low.{side}", value=sides[side]["low"]) for side in SIDES),
                          data=dict(sides=sides, card=dict(version=model.version, dataset=model.card["dataset"], validation=model.card["validation"],
                                                           baseline=model.card["baseline"], split=model.card["split"])))


TOOLS = (PerformanceRating,)
