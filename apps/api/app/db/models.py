"""Logical schema of section 4.2. Times are UTC epoch seconds. Tool tables come with M3, coach and training tables with M4."""
from __future__ import annotations

from typing import Any

from sqlalchemy import JSON, CheckConstraint, ForeignKey, Index, MetaData, UniqueConstraint, text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention={"ix": "ix_%(table_name)s_%(column_0_N_name)s", "uq": "uq_%(table_name)s_%(column_0_N_name)s",
                                           "ck": "ck_%(table_name)s_%(constraint_name)s", "fk": "fk_%(table_name)s_%(column_0_N_name)s", "pk": "pk_%(table_name)s"})
    type_annotation_map = {dict[str, Any]: JSON, list[Any]: JSON}


class Player(Base):
    __tablename__ = "player"
    id: Mapped[int] = mapped_column(primary_key=True)
    provider: Mapped[str]
    normalized_username: Mapped[str] = mapped_column(unique=True)
    display_name: Mapped[str]
    profile_json: Mapped[dict[str, Any]]
    fetched_at: Mapped[int]
    index_json: Mapped[dict[str, Any]]  # etag, last_modified and fresh_until of the archive index


class Archive(Base):
    __tablename__ = "archive"
    __table_args__ = (UniqueConstraint("player_id", "year_month"), CheckConstraint("status in ('known','synced','error')", name="status"))
    id: Mapped[int] = mapped_column(primary_key=True)
    player_id: Mapped[int] = mapped_column(ForeignKey("player.id", ondelete="CASCADE"))
    year_month: Mapped[str]
    status: Mapped[str] = mapped_column(default="known")
    etag: Mapped[str | None]
    last_modified: Mapped[str | None]
    fresh_until: Mapped[int] = mapped_column(default=0)
    last_success_at: Mapped[int | None]
    stored: Mapped[int] = mapped_column(default=0)
    skipped_json: Mapped[dict[str, Any]] = mapped_column(default=dict)


class Game(Base):
    __tablename__ = "game"
    __table_args__ = (Index(None, "end_time_utc", "id"), CheckConstraint("source in ('chesscom','lichess','pgn')", name="source"))
    id: Mapped[str] = mapped_column(primary_key=True)
    source: Mapped[str]
    source_game_key: Mapped[str] = mapped_column(unique=True)
    url: Mapped[str | None]
    pgn: Mapped[str]
    pgn_hash: Mapped[str]
    raw_hash: Mapped[str | None]
    initial_fen: Mapped[str]
    white_name: Mapped[str]
    black_name: Mapped[str]
    white_rating: Mapped[int | None]
    black_rating: Mapped[int | None]
    white_result: Mapped[str | None]
    black_result: Mapped[str | None]
    final_result: Mapped[str]
    termination: Mapped[str]
    end_time_utc: Mapped[int | None]
    time_class: Mapped[str | None]
    time_control: Mapped[str | None]
    rated: Mapped[bool | None]
    rules: Mapped[str]
    ply_count: Mapped[int]
    headers_json: Mapped[dict[str, Any]]
    ingested_at: Mapped[int]


class PlayerGame(Base):
    __tablename__ = "player_game"
    player_id: Mapped[int] = mapped_column(ForeignKey("player.id", ondelete="CASCADE"), primary_key=True)
    game_id: Mapped[str] = mapped_column(ForeignKey("game.id", ondelete="CASCADE"), primary_key=True, index=True)
    player_color: Mapped[str]
    derived_outcome: Mapped[str]


class Move(Base):
    """Written when a game is first opened. Every game is validated on import."""
    __tablename__ = "move"
    game_id: Mapped[str] = mapped_column(ForeignKey("game.id", ondelete="CASCADE"), primary_key=True)
    ply: Mapped[int] = mapped_column(primary_key=True)
    fullmove_no: Mapped[int]
    side: Mapped[str]
    san: Mapped[str]
    uci: Mapped[str]
    before_fen: Mapped[str]
    after_fen: Mapped[str]
    clock_ms: Mapped[int | None]


ACTIVE = "status in ('queued','running')"


class AnalysisRun(Base):
    __tablename__ = "analysis_run"
    __table_args__ = (
        Index(None, "game_id", "cache_key", "status"),
        # Two clicks on Analyze can never start the same work twice.
        Index("uq_analysis_run_active", "cache_key", unique=True, sqlite_where=text(ACTIVE)),
        CheckConstraint("status in ('queued','running','completed','cancelled','failed')", name="status"))
    id: Mapped[str] = mapped_column(primary_key=True)
    game_id: Mapped[str] = mapped_column(ForeignKey("game.id", ondelete="CASCADE"))
    status: Mapped[str]
    preset: Mapped[str]
    engine_json: Mapped[dict[str, Any]]
    profile_json: Mapped[dict[str, Any]]
    versions_json: Mapped[dict[str, Any]]
    input_hash: Mapped[str]
    cache_key: Mapped[str]
    progress: Mapped[int] = mapped_column(default=0)
    total: Mapped[int]
    created_at: Mapped[int]
    started_at: Mapped[int | None]
    finished_at: Mapped[int | None]
    error_code: Mapped[str | None]
    summary_json: Mapped[dict[str, Any] | None]
    moves: Mapped[list["MoveAnalysis"]] = relationship(order_by="MoveAnalysis.ply", passive_deletes=True)


class MoveAnalysis(Base):
    __tablename__ = "move_analysis"
    run_id: Mapped[str] = mapped_column(ForeignKey("analysis_run.id", ondelete="CASCADE"), primary_key=True)
    ply: Mapped[int] = mapped_column(primary_key=True)
    position_before: Mapped[dict[str, Any]]
    position_after: Mapped[dict[str, Any]]
    best_json: Mapped[dict[str, Any] | None]
    played_json: Mapped[dict[str, Any]]
    candidates: Mapped[list[Any]]
    loss_cp: Mapped[int | None]
    loss_win_pct: Mapped[float | None]
    accuracy: Mapped[float | None]
    category: Mapped[str | None]
    reason_codes: Mapped[list[Any]]
    flags: Mapped[list[Any]]
    phase: Mapped[str]
    book: Mapped[bool]
    confidence: Mapped[str]
    evidence_json: Mapped[dict[str, Any]]


class SavedMove(Base):
    __tablename__ = "saved_move"
    __table_args__ = (UniqueConstraint("profile", "game_id", "ply", "run_id"),
                      # SQLite treats NULL run ids as different, so bookmarks without a run need their own rule.
                      Index("uq_saved_move_manual", "profile", "game_id", "ply", unique=True, sqlite_where=text("run_id IS NULL")),
                      CheckConstraint("kind in ('auto','manual')", name="kind"))
    id: Mapped[int] = mapped_column(primary_key=True)
    profile: Mapped[str] = mapped_column(default="local")
    game_id: Mapped[str] = mapped_column(ForeignKey("game.id", ondelete="CASCADE"))
    ply: Mapped[int]
    run_id: Mapped[str | None] = mapped_column(ForeignKey("analysis_run.id", ondelete="CASCADE"))
    kind: Mapped[str]
    category: Mapped[str | None]
    note: Mapped[str] = mapped_column(default="")
    created_at: Mapped[int]


class ToolRun(Base):
    """One run of a milestone 3 tool. It sits beside the review and never changes it."""
    __tablename__ = "tool_run"
    __table_args__ = (Index(None, "cache_key", "status"), Index(None, "game_id", "tool_id"),
                      CheckConstraint("status in ('queued','running','completed','partial','unavailable','failed','cancelled')", name="status"))
    id: Mapped[str] = mapped_column(primary_key=True)
    tool_id: Mapped[str]
    tool_version: Mapped[str]
    game_id: Mapped[str | None] = mapped_column(ForeignKey("game.id", ondelete="CASCADE"))
    player_id: Mapped[int | None] = mapped_column(ForeignKey("player.id", ondelete="CASCADE"))
    review_id: Mapped[str | None] = mapped_column(ForeignKey("analysis_run.id", ondelete="CASCADE"))
    ply: Mapped[int | None]
    settings_json: Mapped[dict[str, Any]]
    cache_key: Mapped[str]
    status: Mapped[str]
    result_json: Mapped[dict[str, Any] | None]
    error_code: Mapped[str | None]
    created_at: Mapped[int]
    finished_at: Mapped[int | None]
    seconds: Mapped[float | None]


class CoachThread(Base):
    """Questions and answers about one game, or about the player's history when game_id is empty."""
    __tablename__ = "coach_thread"
    __table_args__ = (Index(None, "game_id"), Index(None, "player_id"), CheckConstraint("scope in ('game','player')", name="scope"))
    id: Mapped[str] = mapped_column(primary_key=True)
    profile: Mapped[str] = mapped_column(default="local")
    scope: Mapped[str]
    player_id: Mapped[int | None] = mapped_column(ForeignKey("player.id", ondelete="CASCADE"))
    game_id: Mapped[str | None] = mapped_column(ForeignKey("game.id", ondelete="CASCADE"))
    created_at: Mapped[int]
    updated_at: Mapped[int]


class CoachMessage(Base):
    """One question and its answer. The answer is stored only after validation, with how it was checked."""
    __tablename__ = "coach_message"
    __table_args__ = (Index(None, "thread_id", "created_at"),
                      CheckConstraint("status in ('queued','running','completed','failed','cancelled')", name="status"),
                      CheckConstraint("kind in ('move','best','game','question','plan','practice')", name="kind"))
    id: Mapped[str] = mapped_column(primary_key=True)
    thread_id: Mapped[str] = mapped_column(ForeignKey("coach_thread.id", ondelete="CASCADE"))
    run_id: Mapped[str | None] = mapped_column(ForeignKey("analysis_run.id", ondelete="CASCADE"))
    ply: Mapped[int | None]
    kind: Mapped[str]
    language: Mapped[str]
    level: Mapped[str]
    question: Mapped[str] = mapped_column(default="")
    status: Mapped[str]
    answer_json: Mapped[dict[str, Any] | None]
    evidence_json: Mapped[dict[str, Any] | None]  # the packet the answer was checked against
    validation: Mapped[str | None]  # valid | repaired | fallback | template
    problems_json: Mapped[list[Any]] = mapped_column(default=list)
    provider: Mapped[str | None]
    model: Mapped[str | None]
    error_code: Mapped[str | None]
    created_at: Mapped[int]
    finished_at: Mapped[int | None]
    seconds: Mapped[float | None]


class TrainingItem(Base):
    """A position from the player's own reviewed game where a better move was verified by the engine. Each visitor of the
    public site has their own copy (profile); the owner's site uses "local"."""
    __tablename__ = "training_item"
    __table_args__ = (UniqueConstraint("profile", "run_id", "ply"), Index(None, "player_id", "due_at"),
                      CheckConstraint("state in ('new','tried','solved','revealed')", name="state"))
    id: Mapped[str] = mapped_column(primary_key=True)
    profile: Mapped[str] = mapped_column(default="local", server_default="local")
    player_id: Mapped[int] = mapped_column(ForeignKey("player.id", ondelete="CASCADE"))
    game_id: Mapped[str] = mapped_column(ForeignKey("game.id", ondelete="CASCADE"))
    run_id: Mapped[str] = mapped_column(ForeignKey("analysis_run.id", ondelete="CASCADE"))
    ply: Mapped[int]
    fen: Mapped[str]
    side: Mapped[str]
    played_uci: Mapped[str]
    solutions_json: Mapped[list[Any]]  # uci, san, winChance, line, verifiedBy
    best_chance: Mapped[float]
    margin: Mapped[float]
    motifs_json: Mapped[list[Any]]
    state: Mapped[str] = mapped_column(default="new")
    hints: Mapped[int] = mapped_column(default=0)
    created_at: Mapped[int]
    due_at: Mapped[int]


class TrainingAttempt(Base):
    __tablename__ = "training_attempt"
    __table_args__ = (Index(None, "item_id", "created_at"),
                      CheckConstraint("verdict in ('correct','wrong','unverified')", name="verdict"))
    id: Mapped[int] = mapped_column(primary_key=True)
    item_id: Mapped[str] = mapped_column(ForeignKey("training_item.id", ondelete="CASCADE"))
    uci: Mapped[str]
    san: Mapped[str]
    verdict: Mapped[str]
    verified_by: Mapped[str]  # stored | engine | none
    win_chance: Mapped[float | None]
    created_at: Mapped[int]


class Visitor(Base):
    """A browser of the public site, known only by the hash of its random cookie. Its data goes 30 days after its last visit."""
    __tablename__ = "visitor"
    profile: Mapped[str] = mapped_column(primary_key=True)
    first_seen: Mapped[int]
    last_seen: Mapped[int] = mapped_column(index=True)


class VisitorGame(Base):
    """A PGN game imported by one visitor of the public site. The game row is shared; the list is not."""
    __tablename__ = "visitor_game"
    profile: Mapped[str] = mapped_column(primary_key=True)
    game_id: Mapped[str] = mapped_column(ForeignKey("game.id", ondelete="CASCADE"), primary_key=True, index=True)
    created_at: Mapped[int]
