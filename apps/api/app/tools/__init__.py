"""The analysis tools of milestone 3. Only the tools listed here are installed."""
from __future__ import annotations

from . import adapters, deep, features, history, metrics, rating, style, tactics
from .base import Tool


def default_tools() -> list[Tool]:
    return [tool() for tool in (*metrics.TOOLS, *deep.TOOLS, *features.TOOLS, *history.TOOLS, *tactics.TOOLS, *adapters.TOOLS, *rating.TOOLS, *style.TOOLS)]
