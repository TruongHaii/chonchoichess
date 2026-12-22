"""SQLite in WAL mode with foreign keys, migrated on start, with consistent backup and restore."""
from __future__ import annotations

from collections.abc import Iterator
from contextlib import closing, contextmanager
from pathlib import Path
import os
import sqlite3
import time

from alembic import command
from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import Engine, create_engine, event
from sqlalchemy.orm import Session, sessionmaker


def connect(path: Path) -> Engine:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    engine = create_engine(f"sqlite:///{path}", connect_args={"timeout": 15}, hide_parameters=True)  # errors in the log name no games or notes

    @event.listens_for(engine, "connect")
    def prepare(connection, _record):
        connection.isolation_level = None  # SQLAlchemy opens every transaction itself, see below
        for pragma in ("journal_mode=WAL", "foreign_keys=ON", "synchronous=NORMAL", "busy_timeout=15000"):
            connection.execute("PRAGMA " + pragma)

    @event.listens_for(engine, "begin")
    def begin(connection):
        # Also covers DDL, so a failed migration rolls back completely. A writer takes its lock at once: a transaction
        # that reads first and writes later is refused when another one has written in between.
        connection.exec_driver_sql("BEGIN IMMEDIATE" if connection.get_execution_options().get("writes") else "BEGIN")

    return engine


class Sessions(sessionmaker[Session]):
    """`with sessions() as db` reads. `with sessions.begin() as db` writes and commits."""

    def __init__(self, engine: Engine):
        super().__init__(engine, expire_on_commit=False)
        self._writer = engine.execution_options(writes=True)

    @contextmanager
    def begin(self) -> Iterator[Session]:
        with self(bind=self._writer) as session, session.begin():
            yield session


def sessions(engine: Engine) -> Sessions:
    return Sessions(engine)


def _config() -> Config:
    config = Config()
    config.set_main_option("script_location", str(Path(__file__).parent / "migrations"))
    return config


def revision(engine: Engine) -> str | None:
    with engine.connect() as connection:
        return MigrationContext.configure(connection).get_current_revision()


def current(engine: Engine) -> bool:
    """Whether the database has every migration of this version."""
    return revision(engine) == ScriptDirectory.from_config(_config()).get_current_head()


def migrate(engine: Engine, target: str = "head") -> None:
    """Upgrade inside one transaction. An existing database is backed up first."""
    config, current = _config(), revision(engine)
    head = ScriptDirectory.from_config(config).get_current_head()
    if current == head:
        return
    path = Path(engine.url.database)
    if current is not None:
        backup(path, path.with_name(f"{path.stem}.before-{head}-{time.strftime('%Y%m%d-%H%M%S')}.sqlite"))
    with engine.connect() as connection:
        # SQLite changes a table by copying it. With foreign keys on, dropping the old copy would delete every row that
        # points to it, so they are off for the migration and checked before it commits. The pragma only works outside a transaction.
        raw = connection.connection.driver_connection  # outside SQLAlchemy, which would open a transaction first
        raw.execute("PRAGMA foreign_keys=OFF")
        try:
            with connection.begin():
                config.attributes["connection"] = connection
                command.upgrade(config, target)
                if broken := connection.exec_driver_sql("PRAGMA foreign_key_check").fetchall():
                    raise RuntimeError(f"The migration left {len(broken)} broken links, nothing was changed")
        finally:
            raw.execute("PRAGMA foreign_keys=ON")


def check(path: Path) -> None:
    with closing(sqlite3.connect(f"file:{path}?mode=ro", uri=True)) as db:
        if (found := db.execute("PRAGMA integrity_check").fetchone()[0]) != "ok":
            raise ValueError(f"{path.name} is damaged: {found}")
        if not db.execute("SELECT 1 FROM sqlite_master WHERE name='alembic_version'").fetchone():
            raise ValueError(f"{path.name} is not a Chốn Chơi Chess database")


def backup(source: Path, target: Path) -> Path:
    """Consistent while the app is running. The copy is checked before it gets its final name."""
    source, target = Path(source), Path(target)
    if not source.exists():
        raise ValueError(f"No database at {source}")
    if target.exists():
        raise ValueError(f"{target} already exists")
    target.parent.mkdir(parents=True, exist_ok=True)
    draft = target.with_name(target.name + ".part")
    draft.unlink(missing_ok=True)
    with closing(sqlite3.connect(source)) as live, closing(sqlite3.connect(draft)) as copy:
        live.backup(copy)
        copy.execute("PRAGMA journal_mode=DELETE")
    os.chmod(draft, 0o600)
    check(draft)
    draft.replace(target)
    return target


def _readable(path: Path) -> bool:
    try:
        check(path)
        return True
    except ValueError:
        return False
    except sqlite3.DatabaseError as error:
        if getattr(error, "sqlite_errorcode", 0) & 0xFF in (sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED):
            raise  # in use, not damaged
        return False


def restore(source: Path, target: Path) -> Path | None:
    """Replace the database with a checked backup. The current one is kept next to it, also when it is damaged."""
    source, target = Path(source), Path(target)
    check(source)
    kept = None
    if target.exists():
        moment = time.strftime("%Y%m%d-%H%M%S")
        if _readable(target):
            kept = backup(target, target.with_name(f"{target.stem}.replaced-{moment}.sqlite"))
        else:
            kept = target.with_name(f"{target.stem}.damaged-{moment}.sqlite")
            for ending in ("-wal", "-shm", ""):  # together they may still help to rescue something
                if (part := Path(f"{target}{ending}")).exists():
                    part.rename(f"{kept}{ending}")
    target.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(source)) as saved, closing(sqlite3.connect(target)) as live:
        saved.backup(live)
    return kept
