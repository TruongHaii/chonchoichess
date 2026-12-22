"""Every setting comes from the environment. Nothing here can be changed from the UI."""
from __future__ import annotations

from dataclasses import dataclass, field
from functools import lru_cache
import os
from pathlib import Path
import shutil

ROOT = Path(__file__).resolve().parents[4]
VERSION = "1.0.0"
DEFAULT_COACH_MODEL = "gemma4:e4b"  # chosen on the owner's Mac, see docs/analysis/coach-rubric.md


def _int(name: str, default: int, low: int, high: int) -> int:
    value = int(os.environ.get(name, default))
    if not low <= value <= high:
        raise ValueError(f"{name} must be between {low} and {high}")
    return value


def find_engine() -> str | None:
    """CHESS_LAB_ENGINE first, then the usual Homebrew, MacPorts and Linux locations."""
    given = os.environ.get("CHESS_LAB_ENGINE")
    if given:
        return given
    places = ("/opt/homebrew/bin/stockfish", "/usr/local/bin/stockfish", "/opt/local/bin/stockfish", "/usr/games/stockfish")
    return shutil.which("stockfish") or next((p for p in places if os.access(p, os.X_OK)), None)


def find_lc0() -> str | None:
    """CHESS_LAB_LC0 first, then the Homebrew places. LCZero is optional."""
    given = os.environ.get("CHESS_LAB_LC0")
    if given:
        return given
    return shutil.which("lc0") or next((p for p in ("/opt/homebrew/bin/lc0", "/usr/local/bin/lc0") if os.access(p, os.X_OK)), None)


def _origin() -> str | None:
    """The public site's address, https and a host name only, for example https://chonchoichess.com."""
    value = os.environ.get("CHESS_LAB_PUBLIC_ORIGIN", "").strip().rstrip("/")
    if value and not __import__("re").fullmatch(r"https://[a-z0-9-]+(\.[a-z0-9-]+)+", value):
        raise ValueError("CHESS_LAB_PUBLIC_ORIGIN must look like https://chonchoichess.com")
    return value or None


def _path(name: str) -> Path | None:
    return Path(os.environ[name]).expanduser() if os.environ.get(name) else None


@dataclass(frozen=True)
class Settings:
    database: Path = field(default_factory=lambda: Path(os.environ.get("CHESS_LAB_DB", ROOT / ".runtime/chess-lab.sqlite")))
    engine: str | None = field(default_factory=find_engine)
    port: int = field(default_factory=lambda: _int("CHESS_LAB_PORT", 8100, 1024, 65535))
    web_port: int = field(default_factory=lambda: _int("CHESS_LAB_WEB_PORT", 5273, 1024, 65535))
    threads: int = field(default_factory=lambda: _int("CHESS_LAB_THREADS", 2, 1, 16))
    hash_mb: int = field(default_factory=lambda: _int("CHESS_LAB_HASH_MB", 128, 16, 4096))
    queue: int = field(default_factory=lambda: _int("CHESS_LAB_QUEUE", 5, 1, 50))
    job_seconds: int = field(default_factory=lambda: _int("CHESS_LAB_JOB_SECONDS", 3600, 1, 86400))
    max_pgn_bytes: int = field(default_factory=lambda: _int("CHESS_LAB_MAX_PGN_BYTES", 256 * 1024, 1024, 4 * 1024 * 1024))
    max_plies: int = field(default_factory=lambda: _int("CHESS_LAB_MAX_PLIES", 600, 10, 2000))
    # Sent to Chess.com and Lichess only when the owner sets it.
    contact: str = field(default_factory=lambda: os.environ.get("CHESS_LAB_CONTACT", "").strip())
    chesscom: str = field(default_factory=lambda: os.environ.get("CHESS_LAB_CHESSCOM_URL", "https://api.chess.com"))
    lichess: str = field(default_factory=lambda: os.environ.get("CHESS_LAB_LICHESS_URL", "https://lichess.org"))
    web_dist: Path = field(default_factory=lambda: Path(os.environ.get("CHESS_LAB_WEB_DIST", ROOT / "apps/web/dist")))
    # A validated model card from app.analysis.calibration, see docs/analysis/calibration.md
    calibration: Path | None = field(default_factory=lambda: _path("CHESS_LAB_CALIBRATION"))
    # Optional engines and tables, see docs/analysis/optional-engines.md
    lc0: str | None = field(default_factory=find_lc0)
    lc0_weights: Path | None = field(default_factory=lambda: _path("CHESS_LAB_LC0_WEIGHTS"))
    maia: Path | None = field(default_factory=lambda: _path("CHESS_LAB_MAIA"))
    syzygy: tuple[Path, ...] = field(default_factory=lambda: tuple(Path(p).expanduser() for p in os.environ.get("CHESS_LAB_SYZYGY", "").split(os.pathsep) if p))
    # The AI coach, see docs/analysis/coach.md. Local Ollama only; an empty model means template answers only.
    coach_url: str = field(default_factory=lambda: os.environ.get("CHESS_LAB_COACH_URL", "http://127.0.0.1:11434"))
    coach_model: str | None = field(default_factory=lambda: os.environ.get("CHESS_LAB_COACH_MODEL", DEFAULT_COACH_MODEL).strip() or None)
    coach_seconds: int = field(default_factory=lambda: _int("CHESS_LAB_COACH_SECONDS", 180, 10, 900))
    coach_tokens: int = field(default_factory=lambda: _int("CHESS_LAB_COACH_TOKENS", 1400, 100, 4000))
    coach_context: int = field(default_factory=lambda: _int("CHESS_LAB_COACH_CONTEXT", 8192, 2048, 32768))
    # Milestone 5: the public copy, see docs/public-site.md. Off unless both are set.
    public: bool = field(default_factory=lambda: os.environ.get("CHESS_LAB_PUBLIC") == "1")
    public_origin: str | None = field(default_factory=_origin)

    def __post_init__(self):
        if self.public and not self.public_origin:
            raise ValueError("CHESS_LAB_PUBLIC=1 needs CHESS_LAB_PUBLIC_ORIGIN")
        # The public copy forgets PGN games no visitor keeps: on the owner's database that would be the owner's games.
        if self.public and Path(self.database).expanduser().resolve() == (ROOT / ".runtime/chess-lab.sqlite").resolve():
            raise ValueError("The public copy needs its own database, not the owner's own database (see scripts/public)")


@lru_cache
def settings() -> Settings:
    return Settings()
