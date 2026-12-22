"""The /api/v1 surface of milestones 1 and 2."""
from __future__ import annotations

import asyncio
import json
from typing import Annotated

from fastapi import APIRouter, Header, Query, Request, Response
from fastapi.responses import JSONResponse, StreamingResponse
from sqlalchemy import delete, func, select, text
from sqlalchemy.exc import SQLAlchemyError

from .. import db as database
from .. import schemas as s
from ..analysis import performance, pipeline
from .. import public
from ..db.models import AnalysisRun, Game, PlayerGame, SavedMove, ToolRun, VisitorGame
from ..errors import AppError
from ..services import games, history, jobs, pgn
from ..settings import VERSION
from ..tools import base as tools

router = APIRouter(prefix="/api/v1", responses={code: {"model": s.ErrorReply} for code in (404, 422, 429, 503)})
Limit = Annotated[int, Query(ge=1, le=100)]


def _public(request: Request) -> bool:
    return request.app.state.config.public


def _take(request: Request, kind: str) -> None:
    """On the public site, one more costly request of this visitor and address, or TOO_MANY_REQUESTS."""
    if _public(request):
        request.app.state.limits.take(kind, request.state.profile, request.state.address)


@router.get("/health")
def health(request: Request) -> s.Health:
    state, migration, healthy = request.app.state, None, True
    try:
        with state.factory() as session:
            session.execute(text("SELECT 1"))
        migration = database.revision(state.database)
    except SQLAlchemyError:
        healthy = False
    version, reason = state.engine_version()
    return s.Health(status="ok" if healthy and version else "degraded", version=VERSION, database="ok" if healthy else "error", migration=migration,
                    engine=s.EngineHealth(available=version is not None, version=version, reason=reason), mode="public" if state.config.public else "local")


@router.get("/resources")
def resources(request: Request) -> s.Resources:
    """The engine, its budgets, the queues, the disk and the optional parts, for the resource panel."""
    state, config = request.app.state, request.app.state.config
    version, reason = state.engine_version()
    with state.factory() as session:
        count = lambda model, *where: session.scalar(select(func.count()).select_from(model).where(*where))
        jobs = dict(reviewsQueued=count(AnalysisRun, AnalysisRun.status == "queued"), reviewsRunning=count(AnalysisRun, AnalysisRun.status == "running"),
                    toolsQueued=count(ToolRun, ToolRun.status == "queued"), toolsRunning=count(ToolRun, ToolRun.status == "running"))
        storage = dict(games=count(Game), reviews=count(AnalysisRun), toolRuns=count(ToolRun))
    files = [config.database, config.database.with_name(config.database.name + "-wal")]
    storage["databaseBytes"] = sum(f.stat().st_size for f in files if f.exists())
    settings = [s.Setting(name="threads", value=config.threads, env="CHESS_LAB_THREADS"), s.Setting(name="hash", value=config.hash_mb, unit="MB", env="CHESS_LAB_HASH_MB"),
                s.Setting(name="jobSeconds", value=config.job_seconds, unit="s", env="CHESS_LAB_JOB_SECONDS"), s.Setting(name="queue", value=config.queue, env="CHESS_LAB_QUEUE"),
                s.Setting(name="maxPlies", value=config.max_plies, env="CHESS_LAB_MAX_PLIES")]
    optional = [s.OptionalPart(name="lc0", installed=bool(config.lc0), env="CHESS_LAB_LC0"),
                s.OptionalPart(name="lc0Weights", installed=bool(config.lc0_weights and config.lc0_weights.exists()), env="CHESS_LAB_LC0_WEIGHTS"),
                s.OptionalPart(name="maia", installed=bool(config.maia and config.maia.exists()), env="CHESS_LAB_MAIA"),
                s.OptionalPart(name="syzygy", installed=any(p.is_dir() for p in config.syzygy), env="CHESS_LAB_SYZYGY"),
                s.OptionalPart(name="calibration", installed=performance.installed() is not None, env="CHESS_LAB_CALIBRATION")]
    return s.Resources(engine=s.EngineHealth(available=version is not None, version=version, reason=reason), engine_path=config.engine, settings=settings,
                       presets=[s.PresetInfo(name=p.name, depth=p.depth, seconds=p.seconds, multipv=p.multipv) for p in pipeline.PRESETS.values()],
                       jobs=jobs, storage=storage, optional=optional, coach=state.coach.status())


def _player(row) -> s.Player:
    profile = row.profile_json
    return s.Player(username=row.normalized_username, provider=row.provider, display_name=row.display_name, name=profile.get("name"), title=profile.get("title"), url=profile.get("url"), fetched_at=row.fetched_at)


def _card(row: Game, review: str, link: PlayerGame | None = None) -> s.GameCard:
    return s.GameCard(id=row.id, source=row.source, url=row.url, white=s.Side(name=row.white_name, rating=row.white_rating, result=row.white_result),
                      black=s.Side(name=row.black_name, rating=row.black_rating, result=row.black_result), player_color=link and link.player_color,
                      outcome=link and link.derived_outcome, result=row.final_result, termination=row.termination, time_class=row.time_class, time_control=row.time_control,
                      rated=row.rated, end_time=row.end_time_utc, ply_count=row.ply_count, review=review)


@router.post("/players/import")
def import_player(body: s.ImportPlayer, request: Request) -> s.PlayerReply:
    _take(request, "import")
    found = games.import_player(request.app.state.factory, request.app.state.providers, body.username, body.provider)
    return s.PlayerReply(player=_player(found["player"]), coverage=s.Coverage(**found["coverage"]), offline=found["offline"])


def _rules(session, username: str, wanted: s.GameFilters):
    player, span = games.player(session, username), history.interval(wanted.first, wanted.last, history.zone(wanted.tz))
    return player, span, history.conditions(player.id, wanted, span)


@router.get("/players/{username}/games")
def list_games(username: str, request: Request, wanted: Annotated[s.GameQuery, Query()]) -> s.GamePage:
    """Stored games that fit all filters. It never downloads: `period` says whether something may be missing."""
    with request.app.state.factory() as session:
        player, span, rules = _rules(session, username, wanted)
        rows = select(Game, PlayerGame).join(PlayerGame).where(*rules)
        found, more = games.page(session, rows, wanted.cursor, wanted.limit, Game.end_time_utc, history.signature(wanted, player.normalized_username), wanted.sort == "oldest")
        review = games.review_status(session, [g.id for g, _ in found])
        return s.GamePage(items=[_card(g, review.get(g.id, "none"), link) for g, link in found], next_cursor=more, coverage=s.Coverage(**games.coverage(session, player)),
                          totals=s.Totals(**history.totals(session, rules)), period=s.PeriodCoverage(**history.certain(history.Known.load(session, player).months(span))))


@router.get("/players/{username}/calendar")
def calendar_month(username: str, request: Request, wanted: Annotated[s.CalendarQuery, Query()]) -> s.CalendarMonth:
    """Games on each local day of a month, with the same filters as the list."""
    with request.app.state.factory() as session:
        return s.CalendarMonth(**history.month_days(session, games.player(session, username), wanted, wanted.month))


@router.get("/players/{username}/games/{game_id}/match")
def match_game(username: str, game_id: str, request: Request, wanted: Annotated[s.GameFilters, Query()]) -> s.Match:
    """Whether the open game is part of the filtered list, also when it is on another page."""
    with request.app.state.factory() as session:
        rules = _rules(session, username, wanted)[2]
        return s.Match(matches=session.scalar(select(Game.id).join(PlayerGame).where(*rules, Game.id == game_id)) is not None)


@router.post("/players/{username}/cover")
def cover_period(username: str, body: s.CoverRequest, request: Request) -> s.CoverReply:
    """Download what is missing for a period of local days."""
    _take(request, "import")
    span = history.interval(body.first, body.last, history.zone(body.tz))
    return s.CoverReply(**history.cover(request.app.state.factory, request.app.state.providers, username, span))


@router.post("/players/{username}/sync")
def sync_player(username: str, body: s.SyncRequest, request: Request) -> s.SyncReply:
    _take(request, "import")
    state = request.app.state
    done = games.sync(state.factory, state.providers, username, body.months, body.older)
    with state.factory() as session:
        return s.SyncReply(months=[s.MonthResult(**row) for row in done], coverage=s.Coverage(**games.coverage(session, games.player(session, username))))


@router.delete("/players/{username}")
def delete_player(username: str, request: Request) -> s.Deleted:
    """Remove a player, their downloaded games and the reviews of those games from this computer."""
    return s.Deleted(deleted=games.delete_player(request.app.state.factory, username))


@router.post("/games/import-pgn", status_code=201)
def import_pgn(body: s.ImportPgn, request: Request, response: Response) -> s.ImportedGame:
    _take(request, "import")
    name, created = games.import_pgn(request.app.state.factory, body.pgn)
    if _public(request):  # the game is shared, the list of imports is the visitor's
        with request.app.state.factory.begin() as session:
            created = session.get(VisitorGame, (request.state.profile, name)) is None
            if created:
                session.add(VisitorGame(profile=request.state.profile, game_id=name, created_at=games.now()))
    response.status_code = 201 if created else 200
    return s.ImportedGame(id=name, created=created)


@router.get("/games/imported")
def imported_games(request: Request, cursor: str | None = None, limit: Limit = 30) -> s.GamePage:
    """Games from PGN text. They are never counted as games of a Chess.com player."""
    with request.app.state.factory() as session:
        rows = select(Game).where(Game.source == "pgn")
        if _public(request):
            rows = rows.where(Game.id.in_(select(VisitorGame.game_id).where(VisitorGame.profile == request.state.profile)))
        found, more = games.page(session, rows, cursor, limit, Game.ingested_at)
        review = games.review_status(session, [row.id for row, in found])
        return s.GamePage(items=[_card(row, review.get(row.id, "none")) for row, in found], next_cursor=more, coverage=None)


@router.get("/games/{game_id}")
def game_detail(game_id: str, request: Request, player: str | None = None) -> s.GameDetail:
    factory = request.app.state.factory
    moves = games.moves(factory, game_id)
    with factory() as session:
        row, link = games.game(session, game_id), None
        if player:
            link = session.get(PlayerGame, (games.player(session, player).id, game_id))
        runs = list(session.execute(select(AnalysisRun.id, AnalysisRun.status, AnalysisRun.progress, AnalysisRun.error_code).where(AnalysisRun.game_id == game_id).order_by(AnalysisRun.created_at.desc(), text("analysis_run.rowid DESC"))))
        # A finished review is shown first. Without one, the latest partial result is better than nothing.
        best = next((r.id for r in runs if r.status == "completed"), None) or next((r.id for r in runs if r.status not in ("queued", "running") and r.progress), None)
        failed = runs[0] if runs and runs[0].status == "failed" and runs[0].id != best else None
        return s.GameDetail(game=_card(row, games.review_status(session, [game_id]).get(game_id, "none"), link), initial_fen=row.initial_fen, pgn=row.pgn, latest_run_id=best,
                            active_run_id=next((r.id for r in runs if r.status in ("queued", "running")), None),
                            failed_run=s.FailedRun(id=failed.id, error_code=failed.error_code) if failed else None,
                            moves=[s.MoveRow(ply=m.ply, fullmove=m.fullmove_no, side=m.side, san=m.san, uci=m.uci, fen_before=m.before_fen, fen_after=m.after_fen, clock_ms=m.clock_ms) for m in moves])


@router.delete("/games/{game_id}")
def delete_game(game_id: str, request: Request) -> s.Deleted:
    """Remove an imported PGN game. Games of a player go with the player."""
    with request.app.state.factory.begin() as session:
        row = games.game(session, game_id)
        if row.source != "pgn":
            raise AppError("NOT_IMPORTED_GAME", 422, "Only imported PGN games can be deleted one by one")
        if _public(request):  # only from this visitor's list; the game goes when nobody keeps it
            if not session.execute(delete(VisitorGame).where(VisitorGame.profile == request.state.profile, VisitorGame.game_id == game_id)).rowcount:
                raise AppError("GAME_NOT_FOUND", 404, "This game does not exist")
            if session.scalar(select(VisitorGame.game_id).where(VisitorGame.game_id == game_id).limit(1)):
                return s.Deleted(deleted=1)
        session.delete(row)
    return s.Deleted(deleted=1)


@router.post("/games/{game_id}/analyses", status_code=202, responses={200: {"model": s.AnalysisStarted}})
def start_analysis(game_id: str, body: s.AnalysisRequest, request: Request, response: Response) -> s.AnalysisStarted:
    state = request.app.state
    with state.factory() as session:
        row = games.game(session, game_id)
        if _public(request):
            if body.preset not in public.PRESETS or body.force:
                raise public.refused()
            mine = state.owners.of(request.state.profile)
            if mine and session.scalar(select(AnalysisRun.id).where(AnalysisRun.id.in_(mine), AnalysisRun.status.in_(("queued", "running")), AnalysisRun.game_id != game_id).limit(1)):
                raise AppError("REVIEW_ACTIVE", 429, "Your other review is still running. Try again when it is done", True)
    _take(request, "review")
    run, reused = state.jobs.submit(row, body.preset, body.force)
    if _public(request):
        state.owners.add(run.id, request.state.profile)
    response.status_code = 200 if reused else 202
    return s.AnalysisStarted(id=run.id, game_id=game_id, status=run.status, cache_hit=reused)


def _run(session, run_id: str) -> AnalysisRun:
    row = session.get(AnalysisRun, run_id)
    if row is None:
        raise AppError("ANALYSIS_NOT_FOUND", 404, "This review does not exist")
    return row


@router.get("/analyses/{run_id}")
def analysis(run_id: str, request: Request) -> s.Analysis:
    factory, manager = request.app.state.factory, request.app.state.jobs
    # Read before the rows: an event that arrives in between is sent again, never lost.
    last = len(manager.events(run_id, 0) or ())
    with factory() as session:
        game_id = _run(session, run_id).game_id
    moves = {m.ply: m for m in games.moves(factory, game_id)}
    with factory() as session:
        run = _run(session, run_id)
        return s.Analysis(id=run.id, game_id=run.game_id, status=run.status, preset=run.preset, progress=run.progress, total=run.total, created_at=run.created_at,
                          started_at=run.started_at, finished_at=run.finished_at, error_code=run.error_code, engine=run.engine_json, profile=run.profile_json,
                          versions=run.versions_json, last_seq=last, moves=[jobs.from_row(row, moves[row.ply]) for row in run.moves], summary=run.summary_json)


@router.get("/analyses/{run_id}/events", response_class=StreamingResponse,
            responses={200: {"description": "Server-sent events. Each `data` line is a RunEvent.", "model": s.RunEvent, "content": {"text/event-stream": {}}}})
async def analysis_events(run_id: str, request: Request, after: Annotated[int, Query(ge=0)] = 0, last_event_id: Annotated[str | None, Header()] = None) -> Response:
    state = request.app.state
    with state.factory() as session:
        run = _run(session, run_id)
    seen = max(after, int(last_event_id) if last_event_id and last_event_id.isdigit() else 0)
    if (kept := state.jobs.events(run_id, 0)) and seen >= len(kept):
        if kept[-1]["type"] in jobs.DONE:
            return Response(status_code=204)  # the client has everything, and an EventSource stops at this answer
        seen = len(kept)

    async def stream():
        position, quiet = seen, 0
        yield "retry: 2000\n\n"
        while not await request.is_disconnected():
            events = state.jobs.events(run_id, position)
            if events is None:
                # Nothing kept, for example after a restart. The state is final, so the snapshot has the rest.
                with state.factory() as later:
                    status = _run(later, run_id).status
                if status in jobs.DONE:
                    yield _event(dict(runId=run_id, gameId=run.game_id, seq=position + 1, type=status, payload={"snapshot": True}))
                return
            for event in events:
                position = event["seq"]
                yield _event(event)
                if event["type"] in jobs.DONE:
                    return
            quiet = 0 if events else quiet + 1
            if quiet and quiet % 100 == 0:
                yield ": waiting\n\n"
            await asyncio.sleep(.15)
    return StreamingResponse(stream(), media_type="text/event-stream", headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"})


def _event(event: dict) -> str:
    return f"id: {event['seq']}\nevent: {event['type']}\ndata: {json.dumps(event, separators=(',', ':'))}\n\n"


@router.post("/analyses/{run_id}/cancel")
def cancel_analysis(run_id: str, request: Request) -> s.RunState:
    if _public(request):
        request.app.state.owners.check(run_id, request.state.profile)
    run = request.app.state.jobs.cancel(run_id)
    return s.RunState(id=run.id, status=run.status)


@router.delete("/analyses/{run_id}")
def delete_analysis(run_id: str, request: Request) -> s.Deleted:
    with request.app.state.factory.begin() as session:
        run = _run(session, run_id)
        if run.status in ("queued", "running"):
            raise AppError("ANALYSIS_ACTIVE", 409, "Cancel the review before deleting it", True)
        session.delete(run)
    return s.Deleted(deleted=1)


@router.get("/saved-moves")
def saved_moves(request: Request, game_id: Annotated[str | None, Query(alias="gameId")] = None) -> s.SavedMoves:
    with request.app.state.factory() as session:
        # The visitor's own bookmarks, and the ones every review adds.
        rows = select(SavedMove, Game).join(Game).where((SavedMove.profile == request.state.profile) | (SavedMove.kind == "auto")).order_by(SavedMove.created_at.desc(), SavedMove.id.desc()).limit(500)
        if game_id:
            rows = rows.where(SavedMove.game_id == game_id)
        found, shown = list(session.execute(rows)), {}
    for row, game in found:
        shown.setdefault((row.game_id, row.ply, row.kind), (row, game))  # only the newest of several reviews
    return s.SavedMoves(items=[_saved(request, row, game) for row, game in shown.values()])


def _saved(request: Request, row: SavedMove, game: Game) -> s.SavedMove:
    move = games.moves(request.app.state.factory, game.id)[row.ply - 1]
    return s.SavedMove(id=row.id, game_id=row.game_id, ply=row.ply, run_id=row.run_id, kind=row.kind, category=row.category, note=row.note, created_at=row.created_at,
                       san=move.san, side=move.side, fullmove=move.fullmove_no, fen_after=move.after_fen, white=game.white_name, black=game.black_name)


@router.post("/saved-moves", status_code=201)
def save_move(body: s.SaveMove, request: Request, response: Response) -> s.SavedMove:
    """Bookmark a move, or change the note of an existing bookmark."""
    _take(request, "save")
    note = "\n".join(pgn.clean(line, 2000) for line in body.note.splitlines())
    profile = request.state.profile
    with request.app.state.factory.begin() as session:
        game = games.game(session, body.game_id)
        if body.ply > game.ply_count:
            raise AppError("PLY_OUT_OF_RANGE", 422, "The game is shorter than that", plyCount=game.ply_count)
        if body.run_id and _run(session, body.run_id).game_id != game.id:
            raise AppError("RUN_MISMATCH", 422, "This review belongs to another game")
        same = SavedMove.run_id == body.run_id if body.run_id else SavedMove.run_id.is_(None)
        row = session.scalar(select(SavedMove).where(SavedMove.profile == profile, SavedMove.game_id == game.id, SavedMove.ply == body.ply, same))
        if row:
            row.note, response.status_code = note, 200
        else:
            row = SavedMove(profile=profile, game_id=game.id, ply=body.ply, run_id=body.run_id, kind="manual", category=None, note=note, created_at=games.now())
            session.add(row)
        session.flush()
    return _saved(request, row, game)


@router.delete("/saved-moves/{saved_id}")
def delete_saved_move(saved_id: int, request: Request) -> s.Deleted:
    with request.app.state.factory.begin() as session:
        row = session.get(SavedMove, saved_id)
        if row is None or (row.kind == "manual" and row.profile != request.state.profile):
            raise AppError("SAVED_MOVE_NOT_FOUND", 404, "This saved move does not exist")
        if row.kind == "auto" and _public(request):  # shared by every visitor
            raise public.refused()
        if row.kind == "auto":  # every review of the game adds its own, and the list shows them as one
            session.execute(delete(SavedMove).where(SavedMove.profile == row.profile, SavedMove.game_id == row.game_id, SavedMove.ply == row.ply, SavedMove.kind == "auto"))
        else:
            session.delete(row)
    return s.Deleted(deleted=1)


@router.get("/export")
def export(request: Request) -> JSONResponse:
    """All local data in one JSON file."""
    with request.app.state.factory() as session:
        return JSONResponse(games.export(session), headers={"Content-Disposition": 'attachment; filename="chon-choi-chess.json"'})


# --- milestone 3: analysis tools ---

def _tool_run(row, reused: bool = False) -> s.ToolRunReply:
    return s.ToolRunReply(id=row.id, tool_id=row.tool_id, tool_version=row.tool_version, game_id=row.game_id, review_id=row.review_id, ply=row.ply,
                          settings=row.settings_json, status=row.status, error_code=row.error_code, created_at=row.created_at, finished_at=row.finished_at,
                          seconds=row.seconds, cache_hit=reused, result=row.result_json)


@router.get("/tools")
def tool_catalog(request: Request) -> s.ToolCatalog:
    """Every installed tool, with what it needs and whether it can run on this computer now."""
    return s.ToolCatalog(tools=[s.ToolCard(**meta.model_dump(), available=ready.available, reason=ready.reason, setup=ready.setup)
                                for meta, ready in request.app.state.tools.catalog()])


@router.post("/tools/{tool_id}/runs", status_code=202, responses={200: {"model": s.ToolRunReply}})
def run_tool(tool_id: str, body: s.ToolRunRequest, request: Request, response: Response) -> s.ToolRunReply:
    """Instant tools answer with their result. Engine tools are queued, and the reply says how to follow them."""
    if (body.game_id is None) == (body.player is None):
        raise AppError("TOOL_SELECTION", 422, "Choose either a game or a player")
    if body.player and body.ply is not None:
        raise AppError("TOOL_SELECTION", 422, "A move belongs to a game, not to a player")
    _take(request, "tool")
    run, reused = request.app.state.tools.submit(tool_id, tools.Request(game_id=body.game_id, player=body.player, ply=body.ply, run_id=body.run_id, settings=body.settings))
    if _public(request):
        request.app.state.owners.add(run.id, request.state.profile)
    response.status_code = 202 if run.status in ("queued", "running") else 200
    return _tool_run(run, reused)


@router.get("/tool-runs/{run_id}")
def tool_run(run_id: str, request: Request) -> s.ToolRunReply:
    return _tool_run(request.app.state.tools.get(run_id))


@router.post("/tool-runs/{run_id}/cancel")
def cancel_tool_run(run_id: str, request: Request) -> s.ToolRunReply:
    if _public(request):
        request.app.state.owners.check(run_id, request.state.profile)
    return _tool_run(request.app.state.tools.cancel(run_id))


@router.get("/games/{game_id}/tool-runs")
def game_tool_runs(game_id: str, request: Request) -> s.ToolRuns:
    """Every run of every tool on this game, newest first, so that runs can be compared side by side."""
    with request.app.state.factory() as session:
        games.game(session, game_id)
    return s.ToolRuns(items=[_tool_run(row) for row in request.app.state.tools.runs(game_id)])


# --- Milestone 4: the coach and practice ---

def _coach(request: Request, rows) -> list[s.CoachReply]:
    """Replies with the game of each question's thread."""
    from ..db.models import CoachThread
    with request.app.state.factory() as session:
        game_of = dict(session.execute(select(CoachThread.id, CoachThread.game_id).where(CoachThread.id.in_({r.thread_id for r in rows}))).all()) if rows else {}
    return [s.CoachReply(id=r.id, kind=r.kind, game_id=game_of.get(r.thread_id), run_id=r.run_id, ply=r.ply, language=r.language, level=r.level,
                         question=r.question, status=r.status, answer=r.answer_json, validation=r.validation, problems=r.problems_json or [],
                         provider=r.provider, model=r.model, error_code=r.error_code, created_at=r.created_at, finished_at=r.finished_at, seconds=r.seconds)
            for r in rows]


@router.get("/coach")
def coach_status(request: Request) -> s.CoachStatus:
    """Which coach answers now. A model only when it runs on this Mac and is installed; otherwise templates."""
    return s.CoachStatus(**request.app.state.coach.status())


@router.post("/coach/questions", status_code=202)
def coach_ask(body: s.CoachAsk, request: Request) -> s.CoachReply:
    row = request.app.state.coach.ask(body.kind, body.game_id, body.player, body.ply, body.run_id, body.question, body.language, body.level)
    return _coach(request, [row])[0]


@router.get("/coach/questions/{message_id}")
def coach_answer(message_id: str, request: Request) -> s.CoachReply:
    return _coach(request, [request.app.state.coach.get(message_id)])[0]


@router.post("/coach/questions/{message_id}/cancel")
def coach_cancel(message_id: str, request: Request) -> s.CoachReply:
    return _coach(request, [request.app.state.coach.cancel(message_id)])[0]


@router.get("/coach/history")
def coach_history(request: Request, game_id: Annotated[str | None, Query(alias="gameId")] = None, player: str | None = None) -> s.CoachHistory:
    return s.CoachHistory(items=_coach(request, request.app.state.coach.history(game_id, player)))


@router.delete("/coach/history")
def coach_clear(request: Request, game_id: Annotated[str | None, Query(alias="gameId")] = None, player: str | None = None) -> s.Deleted:
    """Without gameId and player, every coach answer is deleted. With them, only that game's or player's."""
    return s.Deleted(deleted=request.app.state.coach.clear(game_id, player))


@router.get("/coach/export")
def coach_export(request: Request) -> s.CoachExport:
    return s.CoachExport(**request.app.state.coach.export())


@router.get("/players/{username}/plan")
def study_plan(username: str, request: Request) -> s.StudyPlan:
    from ..coach.plan import ensure_moves, study
    factory = request.app.state.factory
    with factory() as session:
        player = games.player(session, username).id
    ensure_moves(factory, player)
    with factory() as session:
        return s.StudyPlan(**study(session, player, profile=request.state.profile))


def _practice(item, attempts=()) -> s.PracticeItem:
    from ..coach import training
    return s.PracticeItem(**training.view(item, list(attempts)))


@router.get("/players/{username}/practice")
def practice_list(username: str, request: Request) -> s.PracticeList:
    from ..coach import training
    from ..db.models import TrainingItem
    with request.app.state.factory() as session:
        player = games.player(session, username)
        rows = list(session.scalars(select(TrainingItem).where(TrainingItem.player_id == player.id, TrainingItem.profile == request.state.profile).order_by(TrainingItem.due_at, TrainingItem.created_at)))
        return s.PracticeList(items=[_practice(r, training.attempts(session, r.id)) for r in rows])


@router.post("/players/{username}/practice")
def practice_build(username: str, request: Request) -> s.PracticeList:
    """Adds practice positions from the player's reviewed games that do not have one yet."""
    _take(request, "practice")
    from ..coach import training
    from ..coach.plan import ensure_moves
    factory = request.app.state.factory
    with factory() as session:
        player = games.player(session, username).id
    ensure_moves(factory, player)
    with factory.begin() as session:
        added = training.build(session, player, profile=request.state.profile)
    reply = practice_list(username, request)
    reply.added = added
    return reply


@router.delete("/players/{username}/practice")
def practice_clear(username: str, request: Request) -> s.Deleted:
    from ..coach import training
    with request.app.state.factory.begin() as session:
        return s.Deleted(deleted=training.clear(session, games.player(session, username).id, request.state.profile))


@router.post("/practice/{item_id}/attempts")
def practice_attempt(item_id: str, body: s.PracticeMove, request: Request) -> s.PracticeVerdict:
    from ..coach import training
    _take(request, "practice")
    with request.app.state.factory.begin() as session:
        row, item = training.attempt(session, item_id, body.move.strip(), request.app.state.lend, profile=request.state.profile)
        session.flush()
        return s.PracticeVerdict(verdict=row.verdict, verified_by=row.verified_by, san=row.san, win_chance=row.win_chance,
                                 item=_practice(item, training.attempts(session, item.id)))


@router.post("/practice/{item_id}/hint")
def practice_hint(item_id: str, request: Request) -> s.PracticeHint:
    from ..coach import training
    with request.app.state.factory.begin() as session:
        found = training.hint(session, item_id, request.state.profile)
        return s.PracticeHint(level=found["level"], hints=found.get("hints") or [])


@router.post("/practice/{item_id}/reveal")
def practice_reveal(item_id: str, request: Request) -> s.PracticeItem:
    from ..coach import training
    with request.app.state.factory.begin() as session:
        item = training.reveal(session, item_id, request.state.profile)
        session.flush()
        return _practice(item, training.attempts(session, item.id))
