"""Performance rating card. No number is shown without a validated calibration model."""
from __future__ import annotations

from typing import Protocol


class Estimator(Protocol):
    version: str

    def estimate(self, features: dict) -> dict: ...


_estimator: Estimator | None = None  # the M3 calibration workflow supplies one


def estimate(features: dict) -> dict:
    if _estimator is None:
        return {"available": False, "reason": "NO_CALIBRATED_MODEL", "low": None, "high": None, "modelVersion": None, "sampleSize": None}
    return {"available": True, "reason": None, **_estimator.estimate(features), "modelVersion": _estimator.version}
