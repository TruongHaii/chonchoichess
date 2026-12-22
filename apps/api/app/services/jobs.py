"""One engine job at a time from a bounded queue. Every half-move is committed before it is announced."""
from __future__ import annotations

from collections import OrderedDict
import hashlib
import json
import logging
import threading
import time
from typing import Callable
import uuid

from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from ..analysis import engine as uci, pipeline
from ..db.models import AnalysisRun, Game, MoveAnalysis, SavedMove
from ..errors import AppError
from ..settings import Settings
from . import pgn

log = logging.getLogger("chess_lab.jobs")
DONE = ("completed", "cancelled", "failed")
RETRY = 5.0  # seconds before the worker tries a refused database again
KEEP_EVENTS = 20


class JobTimeout(Exception):
    pass


def to_row(run_id: str, row: dict) -> MoveAnalysis:
    return MoveAnalysis(run_id=run_id, ply=row["ply"], position_before=row["positionBefore"], position_after=row["positionAfter"], best_json=row["best"],
                        played_json=row["played"], candidates=row["candidates"], loss_cp=row["lossCp"], loss_win_pct=row["lossWinPct"], accuracy=row["accuracy"],
                        category=row["classification"], reason_codes=row["reasonCodes"], flags=row["flags"], phase=row["phase"], book=row["book"],
                        confidence=row["confidence"], evidence_json=row["evidence"])


def cache_key(game_id: str, pgn_hash: str, fingerprint, profile: dict, versions: dict) -> str:
    """A finished review is reused while its game, engine, settings and rule versions stay the same."""
    identity = dict(game=game_id, pgn=pgn_hash, engine=fingerprint, profile=profile, versions=versions)
    return hashlib.sha256(json.dumps(identity, sort_keys=True).encode()).hexdigest()


def from_row(row: MoveAnalysis, move) -> dict:
    return dict(ply=row.ply, side=move.side, san=move.san, uci=move.uci, fenBefore=move.before_fen, fenAfter=move.after_fen, positionBefore=row.position_before,
                positionAfter=row.position_after, best=row.best_json, played=row.played_json, candidates=row.candidates, lossCp=row.loss_cp, lossWinPct=row.loss_win_pct,
                accuracy=row.accuracy, classification=row.category, reasonCodes=row.reason_codes, flags=row.flags, phase=row.phase, book=row.book,
                confidence=row.confidence, evidence=row.evidence_json)


class Jobs:
    def __init__(self, factory: sessionmaker[Session], settings: Settings, make_engine: Callable | None = None):
        self._factory, self._settings = factory, settings
        self._make = make_engine or (lambda: uci.Engine(settings.engine, settings.threads, settings.hash_mb))
        self._real = make_engine is None
        self._wake, self._closing = threading.Condition(), False
        self._cancel: dict[str, threading.Event] = {}
        self._events: OrderedDict[str, list[dict]] = OrderedDict()
        self._events_lock = threading.Lock()  # requests and the worker both write events
        self._unsaved: dict[str, AnalysisRun] = {}  # ended, but the database refused to note it
        self._thread = threading.Thread(target=self._loop, name="analysis", daemon=True)

    def start(self) -> None:
        """Work that a crash or shutdown interrupted is reported as failed. Its half-moves stay."""
        with self._factory.begin() as db:
            db.execute(update(AnalysisRun).where(AnalysisRun.status.in_(("queued", "running"))).values(status="failed", error_code="INTERRUPTED", finished_at=int(time.time())))
        self._thread.start()

    def stop(self) -> None:
        with self._wake:
            self._closing = True
            for flag in self._cancel.values():
                flag.set()
            self._wake.notify_all()
        if self._thread.is_alive():
            self._thread.join(timeout=30)

    # --- requests ---

    def engine_info(self) -> dict:
        s = self._settings
        return dict(fingerprint=uci.fingerprint(s.engine) if self._real else "scripted", threads=s.threads, hashMb=s.hash_mb)

    def submit(self, game: Game, preset: str, force: bool) -> tuple[AnalysisRun, bool]:
        """Returns the run and whether a finished one was reused."""
        if not game.ply_count:
            raise AppError("NO_MOVES", 422, "This game has no moves to review")
        info, chosen = self.engine_info(), pipeline.PRESETS[preset]
        profile = dict(preset=preset, depth=chosen.depth, seconds=chosen.seconds, multipv=chosen.multipv, threads=info["threads"], hashMb=info["hashMb"])
        key = cache_key(game.id, game.pgn_hash, info["fingerprint"], profile, pipeline.versions())
        same = select(AnalysisRun).where(AnalysisRun.cache_key == key)
        with self._wake:
            with self._factory() as db:
                if active := db.scalar(same.where(AnalysisRun.status.in_(("queued", "running")))):
                    return active, False
                done = same.where(AnalysisRun.status == "completed").order_by(AnalysisRun.finished_at.desc())
                if not force and (ready := next((run for run in db.scalars(done) if not run.summary_json["provisional"]), None)):
                    return ready, True
                if db.scalar(select(func.count()).select_from(AnalysisRun).where(AnalysisRun.status == "queued")) >= self._settings.queue:
                    raise AppError("QUEUE_FULL", 429, "Too many games are waiting. Try again when one is done", True, limit=self._settings.queue)
            run = AnalysisRun(id=uuid.uuid4().hex, game_id=game.id, status="queued", preset=preset, engine_json=dict(name=None, **info), profile_json=profile,
                              versions_json=pipeline.versions(), input_hash=game.pgn_hash, cache_key=key, progress=0, total=game.ply_count, created_at=int(time.time()))
            try:
                with self._factory.begin() as db:
                    db.add(run)
            except IntegrityError:
                with self._factory() as db:
                    if db.get(Game, game.id) is None:  # deleted since it was read
                        raise AppError("GAME_NOT_FOUND", 404, "This game is not stored here") from None
                    active = db.scalar(same.where(AnalysisRun.status.in_(("queued", "running"))))
                if active is None:
                    raise
                return active, False
            self._cancel[run.id] = threading.Event()
            self._emit(run, "queued", dict(total=run.total))
            self._wake.notify_all()
        return run, False

    def cancel(self, run_id: str) -> AnalysisRun:
        with self._wake:
            with self._factory.begin() as db:
                run = db.get(AnalysisRun, run_id)
                if run is None:
                    raise AppError("ANALYSIS_NOT_FOUND", 404, "This review does not exist")
                waiting = run.status == "queued"
                if waiting:
                    run.status, run.finished_at = "cancelled", int(time.time())
            if flag := self._cancel.get(run_id):
                flag.set()
            if waiting:
                self._emit(run, "cancelled", {})
                self._cancel.pop(run_id, None)
        return run

    def wait(self, run_id: str, timeout: float = 60) -> str:
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            with self._factory() as db:
                if (status := db.get(AnalysisRun, run_id).status) in DONE:
                    return status
            time.sleep(.05)
        raise TimeoutError(run_id)

    # --- events ---

    def _emit(self, run: AnalysisRun, kind: str, payload: dict) -> None:
        with self._events_lock:
            events = self._events.setdefault(run.id, [])
            self._events.move_to_end(run.id)
            events.append(dict(runId=run.id, gameId=run.game_id, seq=len(events) + 1, type=kind, payload=payload))
            # Only finished reviews are forgotten. A client still counts the events of the others.
            ended = [name for name, kept in self._events.items() if name != run.id and kept[-1]["type"] in DONE]
            for name in ended[:max(0, len(self._events) - KEEP_EVENTS)]:
                del self._events[name]

    def events(self, run_id: str, after: int) -> list[dict] | None:
        """None: nothing is kept for this run, so the client has to read its snapshot."""
        with self._events_lock:
            events = self._events.get(run_id)
            return None if events is None else events[after:]

    # --- worker ---

    def _loop(self) -> None:
        """The only worker. It has to survive everything, also a database that cannot be written for a while."""
        while not self._closing:
            try:
                for run in list(self._unsaved.values()):
                    self._finish(run, "failed", "INTERNAL")
                    del self._unsaved[run.id]
                if run := self._claim():
                    self._do(run)
            except Exception as error:
                log.error("the review queue waits for the database: %s", type(error).__name__)
                with self._wake:
                    if not self._closing:
                        self._wake.wait(timeout=RETRY)

    def _claim(self) -> AnalysisRun | None:
        with self._wake:
            run = None
            while not self._closing:
                with self._factory() as db:
                    run = db.scalar(select(AnalysisRun).where(AnalysisRun.status == "queued").order_by(AnalysisRun.created_at, AnalysisRun.id).limit(1))
                if run:
                    break
                self._wake.wait(timeout=5)
            if self._closing:
                return None
            self._cancel.setdefault(run.id, threading.Event())
            with self._factory.begin() as db:
                db.execute(update(AnalysisRun).where(AnalysisRun.id == run.id).values(status="running", started_at=int(time.time())))
            return run

    def _do(self, run: AnalysisRun) -> None:
        try:
            self._work(run, self._cancel[run.id])
        except Exception:
            log.exception("review %s failed", run.id)
            self._unsaved[run.id] = run
        finally:
            with self._wake:  # `stop` goes through these flags while it holds the same lock
                self._cancel.pop(run.id, None)

    def _work(self, run: AnalysisRun, flag: threading.Event) -> None:
        deadline = time.monotonic() + self._settings.job_seconds
        expired = lambda: time.monotonic() > deadline
        with self._factory() as db:
            game = db.get(Game, run.game_id)
        if game is None:
            return self._finish(run, "cancelled", "DELETED")
        rows, engine, status, code = [], None, "completed", None
        try:
            parsed = pgn.parse(game.pgn)
            engine = self._make()
            engine.start()
            run.engine_json = {**run.engine_json, "name": engine.name}
            with self._factory.begin() as db:
                db.execute(update(AnalysisRun).where(AnalysisRun.id == run.id).values(engine_json=run.engine_json))
            self._emit(run, "started", dict(total=run.total, engine=engine.name))
            review = pipeline.Review(engine, pipeline.PRESETS[run.preset], parsed, lambda: flag.is_set() or expired())
            for row in review.run():
                with self._factory.begin() as db:
                    db.add(to_row(run.id, row))
                    db.execute(update(AnalysisRun).where(AnalysisRun.id == run.id).values(progress=row["ply"]))
                rows.append(row)
                self._emit(run, "move", row)
                self._emit(run, "progress", dict(done=len(rows), total=run.total))
        except uci.Cancelled:
            status, code = ("failed", "JOB_TIMEOUT") if expired() and not flag.is_set() else ("cancelled", "SHUTDOWN" if self._closing else None)
        except IntegrityError:
            status, code = "cancelled", "DELETED"  # the game was deleted during its review
        except uci.EngineFailed as error:
            log.warning("engine failed in %s: %s", run.id, error)
            status, code = "failed", "ENGINE_FAILED"
        finally:
            if engine is not None:
                engine.close()
        if status == "completed" and not any(r["classification"] for r in rows):
            status, code = "failed", "ENGINE_FAILED"
        self._finish(run, status, code, rows, None if not rows else pipeline.summarize(rows, run.total, review.opening, review.phases))

    def _finish(self, run: AnalysisRun, status: str, code: str | None, rows: list[dict] = (), summary: dict | None = None) -> None:
        with self._factory.begin() as db:
            kept = db.execute(update(AnalysisRun).where(AnalysisRun.id == run.id).values(status=status, error_code=code, finished_at=int(time.time()), summary_json=summary)).rowcount
            if not kept:
                status, code = "cancelled", "DELETED"
            if status == "completed":
                # A bookmark of the same move and run may already exist. It stays as written and the review adds nothing for it.
                # The run row was written first in this transaction, so no other writer can add one before these.
                taken = set(db.scalars(select(SavedMove.ply).where(SavedMove.run_id == run.id)))
                db.add_all(SavedMove(profile="local", game_id=run.game_id, ply=r["ply"], run_id=run.id, kind="auto", category=r["classification"], note="", created_at=int(time.time()))
                           for r in rows if r["classification"] in ("brilliant", "great") and r["ply"] not in taken)
        self._emit(run, status, dict(errorCode=code, done=len(rows), total=run.total))
