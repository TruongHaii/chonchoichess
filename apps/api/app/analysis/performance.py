"""Performance rating card. No number is shown without a validated calibration model (calibration.py)."""
from __future__ import annotations

from typing import Protocol

UNAVAILABLE = {"available": False, "reason": "NO_CALIBRATED_MODEL", "low": None, "high": None, "modelVersion": None, "sampleSize": None}


class Estimator(Protocol):
    version: str

    def estimate(self, side: dict, time_class: str | None = None) -> dict: ...


_estimator: Estimator | None = None


def install(estimator: Estimator | None) -> None:
    global _estimator
    _estimator = estimator


def installed() -> Estimator | None:
    return _estimator


def estimate(side: dict, time_class: str | None = None) -> dict:
    """One side of a review summary: moves, accuracy, acpl and grade counts."""
    if _estimator is None:
        return dict(UNAVAILABLE)
    return {**_estimator.estimate(side, time_class), "modelVersion": _estimator.version}
