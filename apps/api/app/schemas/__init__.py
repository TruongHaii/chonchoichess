"""Version 1 of the API contract. The web client is generated from it and never computes a metric itself."""
from __future__ import annotations

from datetime import datetime
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field
from pydantic.alias_generators import to_camel

Color = Literal["white", "black"]
Status = Literal["queued", "running", "completed", "cancelled", "failed"]
Category = Literal["brilliant", "great", "best", "excellent", "good", "book", "inaccuracy", "mistake", "miss", "blunder"]
PhaseName = Literal["opening", "middlegame", "endgame"]


class Model(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True, extra="forbid")


class ErrorBody(Model):
    code: str
    message: str
    details: dict[str, Any] = {}
    retryable: bool = False


class ErrorReply(Model):
    error: ErrorBody
    request_id: str


class EngineHealth(Model):
    available: bool
    version: str | None
    reason: str | None


class Setting(Model):
    """One value of the resource panel, with the environment variable that changes it at the next start."""
    name: str
    value: int | float | str | bool | None
    unit: str | None = None
    env: str | None = None


class PresetInfo(Model):
    name: Literal["quick", "standard", "deep"]
    depth: int
    seconds: float
    multipv: int


class OptionalPart(Model):
    name: Literal["lc0", "lc0Weights", "maia", "syzygy", "calibration"]
    installed: bool
    env: str


class Resources(Model):
    """What this Mac gives the analysis, read-only. Values change through the environment and a restart, within the server's caps."""
    engine: EngineHealth
    engine_path: str | None
    settings: list[Setting]
    presets: list[PresetInfo]
    jobs: dict[str, int]
    storage: dict[str, int]
    optional: list[OptionalPart]
    coach: dict[str, Any] | None = None  # provider, model, available, reason, mode


class Health(Model):
    status: Literal["ok", "degraded"]
    version: str
    database: Literal["ok", "error"]
    migration: str | None
    engine: EngineHealth
    mode: Literal["local", "public"] = "local"  # the public copy hides the owner's actions and the AI guide


class ImportPlayer(Model):
    username: str = Field(min_length=1, max_length=60)
    provider: Literal["chesscom", "lichess"] | None = None  # or `lichess:name` as the username


class Player(Model):
    username: str  # `lichess:name` for Lichess players, as in every address
    provider: Literal["chesscom", "lichess"]
    display_name: str
    name: str | None
    title: str | None
    url: str | None
    fetched_at: datetime


class Coverage(Model):
    months_available: int
    months_synced: int
    oldest_synced: str | None
    newest_synced: str | None
    has_older: bool
    last_synced_at: datetime | None
    games_stored: int
    skipped: dict[str, int]


class PlayerReply(Model):
    player: Player
    coverage: Coverage
    offline: bool


LocalDate = Annotated[str, Field(pattern=r"^(19[7-9]\d|2\d{3})-(0[1-9]|1[0-2])-(0[1-9]|[12]\d|3[01])$")]
Zone = Annotated[str, Field(pattern=r"^[A-Za-z0-9_+/-]{1,64}$")]


class GameFilters(Model):
    """`from` and `to` are days in the time zone `tz`, both included."""
    first: LocalDate | None = Field(default=None, alias="from")
    last: LocalDate | None = Field(default=None, alias="to")
    tz: Zone = "UTC"
    outcome: Literal["win", "loss", "draw", "unknown"] | None = None
    side: Color | None = None
    time_class: Literal["bullet", "blitz", "rapid", "daily"] | None = None
    review: Literal["analyzed", "unreviewed"] | None = None
    opponent: str = Field(default="", max_length=40)


class GameQuery(GameFilters):
    sort: Literal["newest", "oldest"] = "newest"
    cursor: str | None = None
    limit: int = Field(default=30, ge=1, le=100)


class CalendarQuery(GameFilters):
    """The month replaces the dates of the filters."""
    month: str = Field(pattern=r"^(19[7-9]\d|2\d{3})-(0[1-9]|1[0-2])$")


class CoverRequest(Model):
    first: LocalDate = Field(alias="from")
    last: LocalDate = Field(alias="to")
    tz: Zone = "UTC"


class CoverReply(Model):
    """`remaining` months need another request."""
    loaded: int
    remaining: int


class PeriodCoverage(Model):
    """Months of a period by what is missing. Only with `complete` is a count the whole truth."""
    complete: bool
    not_loaded: int
    failed: int
    stale: int


class Totals(Model):
    """All stored games that fit the filters, not only those of this page."""
    total: int
    wins: int
    draws: int
    losses: int


class CalendarDay(Model):
    date: str
    count: int
    known: bool
    future: bool


class CalendarMonth(Model):
    month: str
    days: list[CalendarDay]
    coverage: PeriodCoverage
    oldest_month: str | None


class Match(Model):
    matches: bool


class SyncRequest(Model):
    """Named months, or the next `older` ones. Neither: look for new games in the latest month."""
    months: list[str] | None = Field(default=None, max_length=12)
    older: int = Field(default=0, ge=0, le=12)


class MonthResult(Model):
    month: str
    status: Literal["updated", "unchanged", "fresh"]
    added: int


class SyncReply(Model):
    months: list[MonthResult]
    coverage: Coverage


class Side(Model):
    name: str
    rating: int | None
    result: str | None


class GameCard(Model):
    id: str
    source: Literal["chesscom", "lichess", "pgn"]
    url: str | None
    white: Side
    black: Side
    player_color: Color | None
    outcome: Literal["win", "loss", "draw"] | None
    result: Literal["1-0", "0-1", "1/2-1/2"]
    termination: str
    time_class: str | None
    time_control: str | None
    rated: bool | None
    end_time: datetime | None
    ply_count: int
    review: Literal["none", "queued", "running", "completed", "cancelled", "failed"]


class GamePage(Model):
    items: list[GameCard]
    next_cursor: str | None
    coverage: Coverage | None
    totals: Totals | None = None
    period: PeriodCoverage | None = None


class ImportPgn(Model):
    pgn: str


class ImportedGame(Model):
    id: str
    created: bool


class MoveRow(Model):
    ply: int
    fullmove: int
    side: Color
    san: str
    uci: str
    fen_before: str
    fen_after: str
    clock_ms: int | None


class FailedRun(Model):
    """The newest review, when it failed and is not the one that is shown."""
    id: str
    error_code: str | None


class GameDetail(Model):
    game: GameCard
    initial_fen: str
    pgn: str
    moves: list[MoveRow]
    latest_run_id: str | None
    active_run_id: str | None
    failed_run: FailedRun | None


class Evaluation(Model):
    """Always from White's point of view. Unavailable numbers are null, never zero."""
    kind: Literal["cp", "mate", "terminal", "unavailable"]
    white_cp: int | None
    mate_white: int | None
    terminal: Literal["white_win", "black_win", "draw"] | None
    depth: int | None
    nodes: int | None
    bound: Literal["exact-or-unspecified", "lower", "upper"]
    source: str
    reason: str | None
    wdl: list[int] | None = None  # wins, draws, losses per mille for White, when the engine reports them


class RootMove(Model):
    uci: str
    san: str
    eval: Evaluation
    pv: list[str]
    pv_san: list[str]


class Candidate(RootMove):
    rank: int


class MoveReview(Model):
    ply: int
    side: Color
    san: str
    uci: str
    fen_before: str
    fen_after: str
    position_before: Evaluation
    position_after: Evaluation
    best: RootMove | None
    played: RootMove
    candidates: list[Candidate]
    loss_cp: int | None
    loss_win_pct: float | None
    accuracy: float | None
    classification: Category | None
    reason_codes: list[str]
    flags: list[str]
    phase: PhaseName
    book: bool
    confidence: Literal["high", "medium", "low", "none"]
    evidence: dict[str, Any]


class Performance(Model):
    available: bool
    reason: str | None
    low: int | None
    high: int | None
    model_version: str | None
    sample_size: int | None


class PhaseScores(Model):
    opening: float | None
    middlegame: float | None
    endgame: float | None


class Counts(Model):
    brilliant: int
    great: int
    best: int
    excellent: int
    good: int
    book: int
    inaccuracy: int
    mistake: int
    miss: int
    blunder: int


class SideSummary(Model):
    moves: int
    accuracy: float | None
    acpl: float | None
    acpl_moves: int
    counts: Counts
    pending: int
    forced: int
    phases: PhaseScores
    performance: Performance


class Opening(Model):
    available: bool
    eco: str | None
    name: str | None
    deepest_ply: int | None
    book_plies: int
    exit_ply: int | None
    source: str


class Span(Model):
    from_: int = Field(alias="from")
    to: int


class PhaseSummary(Model):
    version: str
    boundaries: dict[PhaseName, Span | None]
    counts: dict[PhaseName, int]


class RunCoverage(Model):
    analyzed: int
    scored: int
    total: int


class Summary(Model):
    provisional: bool
    coverage: RunCoverage
    white: SideSummary
    black: SideSummary
    opening: Opening
    phases: PhaseSummary


class Analysis(Model):
    id: str
    game_id: str
    status: Status
    preset: str
    progress: int
    total: int
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None
    error_code: str | None
    engine: dict[str, Any]
    profile: dict[str, Any]
    versions: dict[str, str]
    last_seq: int
    moves: list[MoveReview]
    summary: Summary | None


class AnalysisRequest(Model):
    preset: Literal["quick", "standard", "deep"] = "standard"
    force: bool = False


class AnalysisStarted(Model):
    id: str
    game_id: str
    status: Status
    cache_hit: bool


class RunState(Model):
    id: str
    status: Status


class RunEvent(Model):
    """One server-sent event. `seq` is also the SSE id, so a reconnect continues after the last one seen."""
    run_id: str
    game_id: str
    seq: int
    type: Literal["queued", "started", "move", "progress", "completed", "failed", "cancelled"]
    payload: dict[str, Any]


class SaveMove(Model):
    game_id: str
    ply: int = Field(ge=1, le=2000)
    run_id: str | None = None
    note: str = Field(default="", max_length=2000)


class SavedMove(Model):
    id: int
    game_id: str
    ply: int
    run_id: str | None
    kind: Literal["auto", "manual"]
    category: Category | None
    note: str
    created_at: datetime
    san: str
    side: Color
    fullmove: int
    fen_after: str
    white: str
    black: str


class SavedMoves(Model):
    items: list[SavedMove]


class Deleted(Model):
    deleted: int


# --- milestone 3: analysis tools ---

ToolStatus = Literal["queued", "running", "completed", "partial", "unavailable", "failed", "cancelled"]


class ToolCard(Model):
    id: str
    version: str
    priority: Literal["P0", "P1"]
    scope: list[Literal["move", "game", "player"]]
    requires: list[str]
    needs_review: bool
    uses_review: bool
    needs_games: bool
    needs_engine: bool
    algorithm: str
    cost: Literal["instant", "engine", "heavy"]
    settings: dict[str, Any]
    available: bool
    reason: str | None
    setup: str | None


class ToolCatalog(Model):
    tools: list[ToolCard]


class ToolRunRequest(Model):
    game_id: str | None = Field(default=None, max_length=40)
    player: str | None = Field(default=None, max_length=60)
    ply: int | None = Field(default=None, ge=1, le=2000)
    run_id: str | None = Field(default=None, max_length=40)
    settings: dict[str, Any] = {}


class ToolRunReply(Model):
    id: str
    tool_id: str
    tool_version: str
    game_id: str | None
    review_id: str | None
    ply: int | None
    settings: dict[str, Any]
    status: ToolStatus
    error_code: str | None
    created_at: datetime
    finished_at: datetime | None
    seconds: float | None
    cache_hit: bool = False
    result: dict[str, Any] | None   # a ToolResult: status, metrics, data, evidence, coverage, warnings, reason


class ToolRuns(Model):
    items: list[ToolRunReply]


# --- Milestone 4: the coach and practice ---

CoachKind = Literal["move", "best", "game", "question", "plan"]


class CoachStatus(Model):
    """Which coach answers: a local model, or fixed templates. Never a remote service."""
    provider: str
    model: str | None
    endpoint: str | None
    remote: bool
    available: bool
    reason: str | None
    mode: Literal["model", "template"]


class CoachAsk(Model):
    kind: CoachKind
    game_id: str | None = None
    player: str | None = Field(default=None, max_length=64)
    ply: int | None = Field(default=None, ge=1, le=2000)
    run_id: str | None = None
    question: str = Field(default="", max_length=500)
    language: Literal["vi", "en"] = "vi"
    level: Literal["beginner", "intermediate", "advanced"] = "beginner"


class CoachReply(Model):
    id: str
    kind: CoachKind
    game_id: str | None
    run_id: str | None
    ply: int | None
    language: str
    level: str
    question: str
    status: Literal["queued", "running", "completed", "failed", "cancelled"]
    answer: dict[str, Any] | None   # section 8.4: summary, claims, recommendations with their verified lines, boardAnnotations, uncertainties, provider
    validation: Literal["valid", "repaired", "fallback", "template"] | None
    problems: list[dict[str, Any]]
    provider: str | None
    model: str | None
    error_code: str | None
    created_at: datetime
    finished_at: datetime | None
    seconds: float | None


class CoachHistory(Model):
    items: list[CoachReply]


class CoachExport(Model):
    version: int
    exported_at: datetime
    threads: list[dict[str, Any]]
    messages: list[dict[str, Any]]
    practice: list[dict[str, Any]]
    attempts: list[dict[str, Any]]


class PracticeItem(Model):
    """Solutions, the played move and the margin appear only once the item is solved or revealed."""
    id: str
    game_id: str
    run_id: str
    ply: int
    fen: str
    side: Literal["white", "black"]
    state: Literal["new", "tried", "solved", "revealed"]
    hints: int
    motifs: list[str]
    due_at: datetime
    created_at: datetime
    attempts: list[dict[str, Any]]
    solutions: list[dict[str, Any]] | None = None
    played: str | None = None
    best_chance: float | None = None
    margin: float | None = None


class PracticeList(Model):
    items: list[PracticeItem]
    added: int = 0


class PracticeMove(Model):
    move: str = Field(min_length=2, max_length=10)


class PracticeVerdict(Model):
    verdict: Literal["correct", "wrong", "unverified"]
    verified_by: Literal["stored", "engine", "none"]
    san: str
    win_chance: float | None
    item: PracticeItem


class PracticeHint(Model):
    level: int
    hints: list[dict[str, Any]]


class StudyPlan(Model):
    sample: dict[str, Any]
    phases: dict[str, Any]
    mistakes: dict[str, Any]
    weaknesses: list[dict[str, Any]]
    practice: dict[str, Any]
    days: list[dict[str, Any]]
    progress: dict[str, Any] | None
