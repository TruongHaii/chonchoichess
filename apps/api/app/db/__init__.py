"""SQLite in WAL mode with foreign keys, migrated on start, with consistent backup and restore."""
from __future__ import annotations

from contextlib import closing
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
        connection.exec_driver_sql("BEGIN")  # also covers DDL, so a failed migration rolls back completely

    return engine


def sessions(engine: Engine) -> sessionmaker[Session]:
    return sessionmaker(engine, expire_on_commit=False)


def _config() -> Config:
    config = Config()
    config.set_main_option("script_location", str(Path(__file__).parent / "migrations"))
    return config


def revision(engine: Engine) -> str | None:
    with engine.connect() as connection:
        return MigrationContext.configure(connection).get_current_revision()


def migrate(engine: Engine, target: str = "head") -> None:
    """Upgrade inside one transaction. An existing database is backed up first."""
    config, current = _config(), revision(engine)
    head = ScriptDirectory.from_config(config).get_current_head()
    if current == head:
        return
    path = Path(engine.url.database)
    if current is not None:
        backup(path, path.with_name(f"{path.stem}.before-{head}-{time.strftime('%Y%m%d-%H%M%S')}.sqlite"))
    with engine.begin() as connection:
        config.attributes["connection"] = connection
        command.upgrade(config, target)


def check(path: Path) -> None:
    with closing(sqlite3.connect(f"file:{path}?mode=ro", uri=True)) as db:
        if (found := db.execute("PRAGMA integrity_check").fetchone()[0]) != "ok":
            raise ValueError(f"{path.name} is damaged: {found}")
        if not db.execute("SELECT 1 FROM sqlite_master WHERE name='alembic_version'").fetchone():
            raise ValueError(f"{path.name} is not a Chess Position Lab database")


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


def restore(source: Path, target: Path) -> Path | None:
    """Replace the database with a checked backup. The current one is kept next to it."""
    source, target = Path(source), Path(target)
    check(source)
    kept = None
    if target.exists():
        kept = backup(target, target.with_name(f"{target.stem}.replaced-{time.strftime('%Y%m%d-%H%M%S')}.sqlite"))
    target.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(source)) as saved, closing(sqlite3.connect(target)) as live:
        saved.backup(live)
    return kept
