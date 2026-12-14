"""Runs tools and keeps their results. Instant tools answer at once, engine tools wait in a queue of their own.

A completed or partial result is reused while its cache key stays the same: the same inputs, the same versions and
settings of the tool and of everything it needs. Unavailable, failed and cancelled runs are kept as a record but never
reused, so installing an engine or asking again tries again.
"""
from __future__ import annotations

from collections.abc import Callable
import dataclasses
import hashlib
import logging
import threading
import time
import uuid

import chess.engine
from pydantic import ValidationError
from sqlalchemy import select, update
from sqlalchemy.orm import Session, sessionmaker

from ..analysis.engine import Cancelled as EngineCancelled, EngineFailed
from ..db.models import AnalysisRun, Game, Move, MoveAnalysis, Player, PlayerGame, ToolRun
from ..errors import AppError
from ..services import games
from ..services.jobs import from_row
from .base import Cancelled, Context, Request, ToolResult
from .registry import Registry

log = logging.getLogger("chess_lab.tools")
KEEP = ("completed", "partial")
ACTIVE = ("queued", "running")


class ToolRuns:
    def __init__(self, factory: sessionmaker[Session], registry: Registry, runtime: Callable[[], dict], seconds: int = 3600,
                 engine: Callable | None = None, queue: int = 5):
        self._factory, self.registry, self._runtime, self._seconds, self._engine, self._queue = factory, registry, runtime, seconds, engine, queue
        self._wake, self._closing = threading.Condition(), False
        self._flags: dict[str, threading.Event] = {}
        self._thread = threading.Thread(target=self._loop, name="tools", daemon=True)

    def start(self) -> None:
        with self._factory.begin() as db:
            db.execute(update(ToolRun).where(ToolRun.status.in_(ACTIVE)).values(status="failed", error_code="INTERRUPTED", finished_at=int(time.time())))
        self._thread.start()

    def stop(self) -> None:
        with self._wake:
            self._closing = True
            for flag in self._flags.values():
                flag.set()
            self._wake.notify_all()
        if self._thread.is_alive():
            self._thread.join(timeout=30)

    # --- what the routes call ---

    def catalog(self) -> list[tuple]:
        runtime = self._runtime()
        return [(tool.metadata, tool.availability(runtime)) for tool in self.registry.tools.values()]

    def submit(self, tool_id: str, request: Request, admit: bool = True) -> tuple[ToolRun, bool]:
        """The stored run, whether it was reused, and nothing else: the caller looks at its status.

        A request may add an engine run only while fewer than `queue` wait; a requirement of a running tool is not a new request.
        """
        tool = self.registry.get(tool_id)
        scope = "move" if request.ply is not None else "player" if request.player else "game"
        if scope not in tool.metadata.scope:
            raise AppError("TOOL_SCOPE", 422, "This tool does not work on this selection", scopes=list(tool.metadata.scope))
        settings = {**tool.metadata.settings, **request.settings}
        if unknown := set(request.settings) - set(tool.metadata.settings):
            raise AppError("TOOL_SETTINGS", 422, "This tool has no such setting", settings=sorted(unknown))
        try:
            tool.validate(settings)
        except (TypeError, ValueError) as error:
            raise AppError("TOOL_SETTINGS", 422, "A setting of this tool is out of range", settings=[str(error)]) from None
        inputs = self._inputs(tool_id, request)
        key = self.registry.key(tool_id, inputs, settings)
        with self._factory() as db:
            reused = db.scalar(select(ToolRun).where(ToolRun.cache_key == key, ToolRun.status.in_((*KEEP, *ACTIVE))).order_by(ToolRun.created_at.desc()).limit(1))
        if reused:
            return reused, True
        row = ToolRun(id=uuid.uuid4().hex, tool_id=tool_id, tool_version=tool.metadata.version, game_id=request.game_id, player_id=inputs.get("playerId"),
                      review_id=inputs.get("review"), ply=request.ply, settings_json=settings, cache_key=key, status="queued", result_json=None,
                      error_code=None, created_at=int(time.time()), finished_at=None, seconds=None)
        unavailable = next((need for need in self.registry.order(tool_id) if not self.registry.tools[need].availability(self._runtime()).available), None)
        with self._wake:  # counting and adding together, so two requests cannot both take the last place
            if admit and not unavailable and self._cost(tool_id) != "instant" and self._waiting() >= self._queue:
                raise AppError("QUEUE_FULL", 429, "Too many tools are waiting. Try again when one is done", True, limit=self._queue)
            with self._factory.begin() as db:
                db.add(row)
        if unavailable:
            reason = self.registry.tools[unavailable].availability(self._runtime()).reason or "UNAVAILABLE"
            return self._end(row.id, ToolResult(status="unavailable", reason=reason if unavailable == tool_id else f"REQUIRES:{unavailable}"), 0.0), False
        if self._cost(tool_id) == "instant":
            return self._execute(row.id), False
        with self._wake:
            self._wake.notify_all()
        return row, False

    def get(self, run_id: str) -> ToolRun:
        with self._factory() as db:
            row = db.get(ToolRun, run_id)
        if row is None:
            raise AppError("TOOL_RUN_NOT_FOUND", 404, "No such tool run")
        return row

    def cancel(self, run_id: str) -> ToolRun:
        row = self.get(run_id)
        if row.status == "queued":
            with self._factory.begin() as db:
                db.execute(update(ToolRun).where(ToolRun.id == run_id, ToolRun.status == "queued").values(status="cancelled", finished_at=int(time.time())))
        elif row.status == "running" and (flag := self._flags.get(run_id)):
            flag.set()
            for _ in range(300):  # the tool stops at its next check
                if self.get(run_id).status != "running":
                    break
                time.sleep(.05)
        return self.get(run_id)

    def runs(self, game_id: str) -> list[ToolRun]:
        with self._factory() as db:
            return list(db.scalars(select(ToolRun).where(ToolRun.game_id == game_id).order_by(ToolRun.created_at.desc())))

    # --- inside ---

    def _waiting(self) -> int:
        with self._factory() as db:
            tools = db.scalars(select(ToolRun.tool_id).where(ToolRun.status == "queued"))
            return sum(1 for name in tools if name in self.registry.tools and self._cost(name) != "instant")

    def _cost(self, tool_id: str) -> str:
        costs = [self.registry.tools[name].metadata.cost for name in self.registry.order(tool_id)]
        return "heavy" if "heavy" in costs else "engine" if "engine" in costs else "instant"

    def _inputs(self, tool_id: str, request: Request) -> dict:
        """What the result depends on. A new review, game text or set of reviewed games gives a new key."""
        found: dict = dict(ply=request.ply)
        with self._factory() as db:
            if request.game_id:
                game = games.game(db, request.game_id)
                found["game"] = game.pgn_hash
                found["gameId"] = game.id  # a run is kept with its game, so two games with the same moves never share one
                if any(self.registry.tools[name].metadata.needs_review or self.registry.tools[name].metadata.uses_review for name in self.registry.order(tool_id)):
                    review = self._review(db, request)
                    found["review"] = review.id if review else None
            if request.player:
                player = games.player(db, request.player)
                found["playerId"] = player.id
                done = db.execute(select(AnalysisRun.id).join(Game, Game.id == AnalysisRun.game_id).where(AnalysisRun.status == "completed",
                                  AnalysisRun.game_id.in_(select(PlayerGame.game_id).where(PlayerGame.player_id == player.id))).order_by(AnalysisRun.id))
                found["reviews"] = [r for (r,) in done]
                ids = db.scalars(select(PlayerGame.game_id).where(PlayerGame.player_id == player.id).order_by(PlayerGame.game_id))
                found["games"] = hashlib.sha256(",".join(ids).encode()).hexdigest()  # stored games count too, reviewed or not
                found["tactics"] = list(db.scalars(select(ToolRun.id).where(ToolRun.tool_id == "tactics", ToolRun.status == "completed", ToolRun.ply.is_(None),
                                                                            ToolRun.game_id.in_(select(PlayerGame.game_id).where(PlayerGame.player_id == player.id))).order_by(ToolRun.id)))
        if request.ply is not None and request.game_id:
            with self._factory() as db:
                if not 1 <= request.ply <= games.game(db, request.game_id).ply_count:
                    raise AppError("PLY_OUT_OF_RANGE", 422, "The game is shorter than that")
        return found

    def _review(self, db: Session, request: Request) -> AnalysisRun | None:
        if request.run_id:
            run = db.get(AnalysisRun, request.run_id)
            if run is None or run.game_id != request.game_id or run.status != "completed":
                raise AppError("RUN_MISMATCH", 422, "This review is not a completed review of this game")
            return run
        found = db.scalars(select(AnalysisRun).where(AnalysisRun.game_id == request.game_id, AnalysisRun.status == "completed").order_by(AnalysisRun.finished_at.desc()))
        return next((run for run in found if not run.summary_json["provisional"]), None)

    def _context(self, row: ToolRun, results: dict, flag: threading.Event) -> Context:
        game, moves, review = None, (), None
        if row.game_id:
            stored = games.moves(self._factory, row.game_id)
            moves = tuple(dict(ply=m.ply, side=m.side, san=m.san, uci=m.uci, fenBefore=m.before_fen, fenAfter=m.after_fen, clockMs=m.clock_ms) for m in stored)
            with self._factory() as db:
                g = db.get(Game, row.game_id)
                game = dict(id=g.id, pgn=g.pgn, initialFen=g.initial_fen, result=g.final_result, timeControl=g.time_control, timeClass=g.time_class,
                            headers=g.headers_json, plyCount=g.ply_count, white=g.white_name, black=g.black_name,
                            whiteRating=g.white_rating, blackRating=g.black_rating)
                if row.review_id:
                    run = db.get(AnalysisRun, row.review_id)
                    by_ply = {m.ply: m for m in stored}
                    rows = db.scalars(select(MoveAnalysis).where(MoveAnalysis.run_id == run.id).order_by(MoveAnalysis.ply))
                    review = dict(id=run.id, preset=run.preset, versions=run.versions_json, profile=run.profile_json, engine=run.engine_json,
                                  summary=run.summary_json, rows=tuple(from_row(r, by_ply[r.ply]) for r in rows))
        return Context(game=game, moves=moves, review=review, results=results, settings=row.settings_json, history=self._history(row), facts=self._facts(row), runtime=self._runtime(), flag=flag,
                       games=self._games(row) if any(self.registry.tools[n].metadata.needs_games for n in self.registry.order(row.tool_id)) else ())

    def _games(self, row: ToolRun) -> tuple[dict, ...]:
        """Every stored game of the player with its moves, newest first."""
        if not row.player_id:
            return ()
        with self._factory() as db:
            found = list(db.execute(select(Game, PlayerGame).join(PlayerGame, PlayerGame.game_id == Game.id).where(PlayerGame.player_id == row.player_id)
                                    .order_by(Game.end_time_utc.desc(), Game.id)))
            moves: dict[str, list[str]] = {}
            clocks: dict[str, list[int | None]] = {}
            for game_id, uci, clock in db.execute(select(Move.game_id, Move.uci, Move.clock_ms).where(Move.game_id.in_(select(PlayerGame.game_id).where(PlayerGame.player_id == row.player_id))).order_by(Move.game_id, Move.ply)):
                moves.setdefault(game_id, []).append(uci)
                clocks.setdefault(game_id, []).append(clock)
        for g, _ in found:
            if len(moves.get(g.id, ())) != g.ply_count:  # moves are stored when a game is first opened
                try:
                    stored = games.moves(self._factory, g.id)
                    moves[g.id], clocks[g.id] = [m.uci for m in stored], [m.clock_ms for m in stored]
                except AppError:
                    moves[g.id], clocks[g.id] = [], []
        return tuple(dict(gameId=g.id, color=link.player_color, outcome=link.derived_outcome, endTime=g.end_time_utc, timeClass=g.time_class,
                          initialFen=g.initial_fen, moves=tuple(moves.get(g.id, ())), clocks=tuple(clocks.get(g.id, ())), timeControl=g.time_control,
                          termination=g.termination, ratings=dict(white=g.white_rating, black=g.black_rating)) for g, link in found)

    def _facts(self, row: ToolRun) -> dict:
        """All stored games of a player, so a tool can show how the reviewed ones were selected."""
        if not row.player_id:
            return {}
        with self._factory() as db:
            found = db.execute(select(PlayerGame.derived_outcome, Game.time_class).join(Game, Game.id == PlayerGame.game_id).where(PlayerGame.player_id == row.player_id))
            rows = list(found)
        return dict(games=len(rows), outcomes={o: sum(r[0] == o for r in rows) for o in ("win", "draw", "loss")},
                    timeClasses={c: sum((r[1] or "unknown") == c for r in rows) for c in sorted({r[1] or "unknown" for r in rows})})

    def _history(self, row: ToolRun) -> tuple[dict, ...]:
        """Summaries of the player's reviewed games, newest first. Filled only for player tools."""
        if not row.player_id:
            return ()
        with self._factory() as db:
            found = db.execute(select(Game, PlayerGame, AnalysisRun).join(PlayerGame, PlayerGame.game_id == Game.id)
                               .join(AnalysisRun, AnalysisRun.game_id == Game.id).where(PlayerGame.player_id == row.player_id, AnalysisRun.status == "completed")
                               .order_by(Game.end_time_utc.desc(), AnalysisRun.finished_at.desc()))
            tactics = {}
            # Whole-game runs only: a run of one move holds that move's events, not the game's.
            for stored in db.scalars(select(ToolRun).where(ToolRun.tool_id == "tactics", ToolRun.status == "completed", ToolRun.ply.is_(None),
                                                           ToolRun.game_id.in_(select(PlayerGame.game_id).where(PlayerGame.player_id == row.player_id))).order_by(ToolRun.created_at)):
                tactics[stored.review_id] = stored.result_json["data"]  # the latest run for each review
            seen, out = set(), []
            for game, link, run in found:
                if game.id in seen or run.summary_json["provisional"]:
                    continue
                seen.add(game.id)
                out.append(dict(gameId=game.id, color=link.player_color, outcome=link.derived_outcome, endTime=game.end_time_utc, timeClass=game.time_class, plies=game.ply_count,
                                timeControl=game.time_control, rated=game.rated, ratings=dict(white=game.white_rating, black=game.black_rating),
                                reviewId=run.id, preset=run.preset, versions=run.versions_json, summary=run.summary_json, tactics=tactics.get(run.id)))
            return tuple(out)

    def _execute(self, run_id: str) -> ToolRun:
        """Runs a stored run and everything it needs, in this thread."""
        with self._factory.begin() as db:  # whoever changes queued to running owns the run
            claimed = db.execute(update(ToolRun).where(ToolRun.id == run_id, ToolRun.status == "queued").values(status="running")).rowcount
        row = self.get(run_id)
        if not claimed:
            return row
        flag = self._flags.setdefault(run_id, threading.Event())
        begin = time.monotonic()
        timer = threading.Timer(self._seconds, flag.set)
        timer.daemon = True
        timer.start()
        try:
            request = Request(game_id=row.game_id, player=None, ply=row.ply, run_id=row.review_id, settings=row.settings_json)
            results = {}
            for need in self.registry.order(row.tool_id)[:-1]:
                done = self._need(need, row)
                results[need] = ToolResult.model_validate(done.result_json) if done.result_json else ToolResult(status="failed", reason=done.error_code)
            tool = self.registry.tools[row.tool_id]
            context = self._context(row, results, flag)
            if tool.metadata.needs_review and row.game_id and context.review is None:
                result = ToolResult(status="unavailable", reason="NO_REVIEW")
            elif tool.metadata.needs_engine:
                result = self._with_engine(tool, request, context)
            else:
                result = tool.run(request, context)
                if not isinstance(result, ToolResult):
                    raise TypeError("a tool has to return a ToolResult")
            return self._end(run_id, result, time.monotonic() - begin)
        except Cancelled:
            code = "TIMEOUT" if time.monotonic() - begin >= self._seconds else None
            return self._end(run_id, None, time.monotonic() - begin, "failed" if code else "cancelled", code)
        except AppError as error:
            return self._end(run_id, None, time.monotonic() - begin, "failed", error.code)
        except (ValidationError, TypeError, ValueError, KeyError, IndexError) as error:
            log.error("tool %s failed: %s", row.tool_id, type(error).__name__)
            return self._end(run_id, None, time.monotonic() - begin, "failed", "TOOL_FAILED")
        except (chess.engine.EngineError, OSError, TimeoutError) as error:  # LCZero that does not start or stops answering
            log.error("tool %s: its engine failed: %s", row.tool_id, type(error).__name__)
            return self._end(run_id, None, time.monotonic() - begin, "failed", "ENGINE_FAILED")
        except Exception as error:  # whatever happens, a run that was claimed is finished
            log.error("tool %s failed: %s", row.tool_id, type(error).__name__)
            return self._end(run_id, None, time.monotonic() - begin, "failed", "TOOL_FAILED")
        finally:
            timer.cancel()
            self._flags.pop(run_id, None)

    def _with_engine(self, tool, request: Request, context: Context) -> ToolResult:
        """A Stockfish process of the tool's own, closed afterwards whatever happens. Reviews keep theirs."""
        if self._engine is None:
            return ToolResult(status="unavailable", reason="NO_ENGINE")
        engine = self._engine()
        try:
            engine.start()
            return tool.run(request, dataclasses.replace(context, engine=engine))
        except EngineFailed:
            raise AppError("ENGINE_FAILED", 503, "The engine stopped") from None
        except EngineCancelled:
            raise Cancelled from None
        finally:
            engine.close()

    def _need(self, tool_id: str, parent: ToolRun) -> ToolRun:
        """A required tool for the same selection, reused when it is stored."""
        player = None
        if parent.player_id:
            with self._factory() as db:
                player = db.get(Player, parent.player_id).normalized_username
        run, _ = self.submit(tool_id, Request(game_id=parent.game_id, player=player, ply=parent.ply, run_id=parent.review_id), admit=False)
        if run.status == "queued":
            run = self._execute(run.id)
        end = time.monotonic() + self._seconds
        while run.status in ACTIVE and time.monotonic() < end:  # another thread is running it
            time.sleep(.1)
            run = self.get(run.id)
        return run

    def _end(self, run_id: str, result: ToolResult | None, seconds: float, status: str | None = None, code: str | None = None) -> ToolRun:
        values = dict(status=status or result.status, finished_at=int(time.time()), seconds=round(seconds, 3), error_code=code or (result.reason if result else None),
                      result_json=result.model_dump(mode="json", by_alias=True) if result else None)
        with self._factory.begin() as db:
            db.execute(update(ToolRun).where(ToolRun.id == run_id).values(**values))
        return self.get(run_id)

    def _loop(self) -> None:
        while not self._closing:
            try:
                with self._wake:
                    with self._factory() as db:
                        waiting = db.scalars(select(ToolRun).where(ToolRun.status == "queued").order_by(ToolRun.created_at, ToolRun.id))
                        # Instant runs belong to the request that made them. A tool that was uninstalled since stays queued no longer.
                        row = next((r for r in waiting if r.tool_id not in self.registry.tools or self._cost(r.tool_id) != "instant"), None)
                    if row is None:
                        self._wake.wait(timeout=5)
                        continue
                if row.tool_id not in self.registry.tools:
                    self._end(row.id, None, 0.0, "failed", "TOOL_NOT_FOUND")
                else:
                    self._execute(row.id)
            except Exception as error:  # the worker has to survive a database that is busy for a while
                log.error("the tool queue waits: %s", type(error).__name__)
                with self._wake:
                    if not self._closing:
                        self._wake.wait(timeout=5)
