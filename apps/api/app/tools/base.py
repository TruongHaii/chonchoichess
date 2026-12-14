"""What every analysis tool of milestone 3 is made of. A tool reads stored facts and returns typed results. It never changes the review.

Tools run in worker threads with a cancellation flag, not as coroutines: the app has one Stockfish process per job and
no event loop of its own in the workers. The contract of section 7.4 holds otherwise.
"""
from __future__ import annotations

from dataclasses import dataclass, field
import threading
from typing import Any, Literal, Protocol

from pydantic import BaseModel, ConfigDict, Field
from pydantic.alias_generators import to_camel

Scope = Literal["move", "game", "player"]
Cost = Literal["instant", "engine", "heavy"]
Outcome = Literal["completed", "partial", "unavailable", "failed", "cancelled"]


class Typed(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True, extra="forbid", frozen=True)


class ToolMetadata(Typed):
    id: str = Field(pattern=r"^[a-z][a-z0-9-]{1,40}$")
    version: str
    priority: Literal["P0", "P1"]
    scope: tuple[Scope, ...]
    requires: tuple[str, ...] = ()       # other tools, run first and handed over as results
    needs_review: bool = True            # a completed review of the game
    uses_review: bool = False            # reads a review when there is one, and works without
    needs_games: bool = False            # player tools: every stored game of the player with its moves
    needs_engine: bool = False           # borrows a Stockfish process of its own while it runs
    algorithm: str
    cost: Cost = "instant"
    settings: dict[str, Any] = {}        # defaults, part of the cache key


class Availability(Typed):
    available: bool
    reason: str | None = None            # a code the page explains
    setup: str | None = None             # where the owner finds the setup steps


class Metric(Typed):
    name: str
    value: float | int | str | bool | None
    unit: str | None = None              # cp, percent, points, seconds, count, ply


class Evidence(Typed):
    run_id: str | None = None
    ply: int | None = None
    fen_hash: str | None = None
    pv: tuple[str, ...] = ()
    depth: int | None = None
    feature: str | None = None


class ToolResult(Typed):
    status: Outcome
    metrics: tuple[Metric, ...] = ()
    data: dict[str, Any] = {}            # the typed detail of this tool, checked by its own model
    evidence: tuple[Evidence, ...] = ()
    coverage: dict[str, int] = {}
    warnings: tuple[str, ...] = ()
    reason: str | None = None            # why it is unavailable, partial or failed


def bounded(settings: dict, name: str, low: float, high: float, whole: bool = True) -> None:
    """A numeric setting within its range. Booleans, text and fractions of whole settings are refused, so nothing is stored for them."""
    value = settings[name]
    kinds = (int,) if whole else (int, float)
    if isinstance(value, bool) or not isinstance(value, kinds) or not low <= value <= high:
        raise ValueError(name)


class Cancelled(Exception):
    """Raised inside a tool when its flag is set."""


@dataclass(frozen=True)
class Request:
    game_id: str | None = None
    player: str | None = None
    ply: int | None = None
    run_id: str | None = None
    settings: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class Context:
    """Everything a tool may read. Nothing in it can write."""
    game: dict | None
    moves: tuple[dict, ...]
    review: dict | None                  # the review the tool builds on: id, preset, versions, summary and rows
    results: dict[str, ToolResult]       # of the required tools
    settings: dict[str, Any]
    engine: Any = None                   # a borrowed engine for engine tools, None otherwise
    history: tuple[dict, ...] = ()       # reviewed games of a player, for player tools
    facts: dict = field(default_factory=dict)  # about all stored games of a player, reviewed or not
    games: tuple[dict, ...] = ()         # every stored game of a player with its moves, for tools with needs_games
    runtime: dict = field(default_factory=dict)  # settings and engine, for tools that open optional engines
    flag: threading.Event = field(default_factory=threading.Event)

    def check(self) -> None:
        if self.flag.is_set():
            raise Cancelled


class Tool(Protocol):
    metadata: ToolMetadata

    def availability(self, runtime: dict) -> Availability: ...

    def validate(self, settings: dict) -> None:
        """Raise ValueError for a setting out of range. Runs before anything is stored or queued."""

    def run(self, request: Request, context: Context) -> ToolResult: ...
