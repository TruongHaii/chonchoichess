"""Application factory. One process, loopback only, same origin only."""
from __future__ import annotations

from contextlib import asynccontextmanager
import logging
from pathlib import Path
import threading
import time
import uuid
from urllib.parse import urlsplit

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, JSONResponse
from starlette.exceptions import HTTPException

from . import db as database
from .analysis import calibration, performance
from .analysis.engine import Engine, EngineFailed, fingerprint
from .errors import AppError
from . import public
from .routes import router
from .services import chesscom, lichess
from .tools import default_tools
from .tools.registry import Registry
from .tools.runner import ToolRuns
from .coach.provider import Budget as CoachBudget, Ollama
from .coach.service import Coach
from .services.jobs import Jobs
from .settings import VERSION, Settings, settings

log = logging.getLogger("chess_lab")
LOCAL = ("127.0.0.1", "localhost", "[::1]")
POLICY = "default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'"


def engine_probe(config: Settings):
    """Start Stockfish once per binary to learn its version. One start at a time, and a failure is kept for a minute."""
    known: dict[str, tuple[str | None, str | None]] = {}
    failed: dict[str, float] = {}
    lock = threading.Lock()

    def probe() -> tuple[str | None, str | None]:
        try:
            mark = fingerprint(config.engine)
        except AppError as error:
            return None, error.code
        with lock:
            if mark not in known and failed.get(mark, 0) <= time.monotonic():
                try:
                    with Engine(config.engine, 1, 16) as engine:
                        known[mark] = engine.name, None
                except EngineFailed:
                    failed[mark] = time.monotonic() + 60
            return known.get(mark, (None, "ENGINE_FAILED"))
    return probe


def calibrated(config: Settings):
    """The validated performance model, if one is configured. A broken or unvalidated file shows no number and is logged."""
    if not config.calibration:
        return None
    try:
        return calibration.Model.load(config.calibration)
    except (OSError, ValueError, KeyError) as error:
        log.warning("the performance model was not loaded: %s", type(error).__name__)
        return None


def create(config: Settings | None = None, *, transport=None, make_engine=None, sleep=time.sleep, tools=None, coach=None) -> FastAPI:
    config = config or settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        app.state.config = config
        app.state.database = database.connect(config.database)
        database.migrate(app.state.database)
        app.state.factory = database.sessions(app.state.database)
        performance.install(calibrated(config))
        app.state.providers = dict(chesscom=chesscom.Client(transport, sleep), lichess=lichess.Client(transport, sleep))
        app.state.jobs = Jobs(app.state.factory, config, make_engine)
        app.state.engine_version = (lambda: ("scripted", None)) if make_engine else engine_probe(config)
        runtime = lambda: dict(engine=app.state.engine_version()[0], settings=config)
        lend = make_engine or (lambda: Engine(config.engine, config.threads, config.hash_mb))  # for tools that search themselves
        app.state.tools = ToolRuns(app.state.factory, Registry(default_tools() if tools is None else tools), runtime, config.job_seconds, lend, config.queue)
        model = coach if coach is not None else (Ollama(config.coach_url, config.coach_model) if config.coach_model else None)
        app.state.coach = Coach(app.state.factory, model, lend if config.engine or make_engine else None,
                                CoachBudget(seconds=config.coach_seconds, tokens=config.coach_tokens, context=config.coach_context), config.queue)
        app.state.lend = lend if config.engine or make_engine else None
        app.state.limits, app.state.owners, app.state.seen = public.Limits(), public.Owners(), public.Seen(app.state.factory)
        forgetter = public.Forgetter(app.state.factory) if config.public else None
        app.state.jobs.start()
        app.state.tools.start()
        app.state.coach.start()
        if forgetter:
            forgetter.start()
        try:
            yield
        finally:
            if forgetter:
                forgetter.stop()
            app.state.coach.stop()
            app.state.tools.stop()
            app.state.jobs.stop()
            for provider in app.state.providers.values():
                provider.close()
            app.state.database.dispose()

    app = FastAPI(title="Chốn Chơi Chess", version=VERSION, lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url="/api/v1/openapi.json")
    app.include_router(router)

    def failure(request: Request, status: int, code: str, message: str, retryable=False, details=None) -> JSONResponse:
        headers = {"Retry-After": str(details["retryAfter"])} if details and "retryAfter" in details else None
        return JSONResponse(dict(error=dict(code=code, message=message, details=details or {}, retryable=retryable), requestId=getattr(request.state, "id", "")), status, headers)

    @app.exception_handler(AppError)
    async def known(request: Request, error: AppError):
        return failure(request, error.status, error.code, error.message, error.retryable, error.details)

    @app.exception_handler(RequestValidationError)
    async def invalid(request: Request, error: RequestValidationError):
        fields = [dict(field=".".join(str(p) for p in row["loc"][1:]), problem=row["msg"]) for row in error.errors()[:10]]
        return failure(request, 422, "INVALID_REQUEST", "The request is not valid", details=dict(fields=fields))

    @app.exception_handler(HTTPException)
    async def http(request: Request, error: HTTPException):
        return failure(request, error.status_code, {404: "NOT_FOUND", 405: "METHOD_NOT_ALLOWED"}.get(error.status_code, "HTTP_ERROR"), "Not found" if error.status_code == 404 else "Not allowed")

    site = urlsplit(config.public_origin).hostname if config.public else None

    @app.middleware("http")
    async def guard(request: Request, call_next):
        """Names other than this computer, and on the public copy its own name, are refused, so a website cannot reach
        the API through DNS or a form."""
        request.state.id, begin = uuid.uuid4().hex[:12], time.monotonic()
        host, origin = request.headers.get("host", ""), request.headers.get("origin")
        name = host.rsplit(":", 1)[0] if not host.startswith("[") else host.split("]")[0] + "]"
        outside = config.public and name == site
        if name not in LOCAL and not outside:
            return failure(request, 403, "FORBIDDEN_HOST", "Only this computer may use the app")
        request.state.profile, fresh = "local", None
        if config.public:
            token, new = public.token(request.cookies.get(public.COOKIE))
            request.state.profile, request.state.address = public.profile(token), public.address(request.client and request.client.host, request.headers)
            fresh = token if new else None
            if public.owner_only(request.method, request.url.path):
                error = public.refused()
                return failure(request, error.status, error.code, error.message)
            if request.url.path.startswith("/api/"):
                try:
                    app.state.limits.take("request", request.state.profile, request.state.address)
                except AppError as error:
                    return failure(request, error.status, error.code, error.message, True, error.details)
                await run_in_threadpool(app.state.seen.touch, request.state.profile)
        if request.method not in ("GET", "HEAD"):
            allowed = {f"http://{name}:{port}" for name in LOCAL for port in (config.port, config.web_port)} | ({config.public_origin} if config.public else set())
            if (origin is not None and origin not in allowed) or request.headers.get("sec-fetch-site") in ("cross-site", "same-site"):
                return failure(request, 403, "FORBIDDEN_ORIGIN", "This request came from another website")
            size = request.headers.get("content-length", "0")
            if not size.isdigit() or int(size) > config.max_pgn_bytes * 2 + 4096 or "chunked" in request.headers.get("transfer-encoding", ""):
                return failure(request, 413, "BODY_TOO_LARGE", "The request is too large")
        try:
            response = await call_next(request)
        except Exception:
            log.exception("request %s failed", request.state.id)
            response = failure(request, 500, "INTERNAL", "Something went wrong. The log has the details", True)
        response.headers.update({"X-Request-ID": request.state.id, "X-Content-Type-Options": "nosniff", "Referrer-Policy": "no-referrer", "Content-Security-Policy": POLICY})
        if outside:
            response.headers["Strict-Transport-Security"] = "max-age=31536000"
        if fresh:
            response.set_cookie(public.COOKIE, fresh, max_age=365 * public.DAY, path="/", httponly=True, samesite="lax", secure=bool(outside))
        if request.url.path.startswith("/api/"):
            response.headers.setdefault("Cache-Control", "no-store")
            route = request.scope.get("route")  # the pattern, so the log does not list the players somebody looked up
            log.info("%s %s %s %s %dms", request.state.id, request.method, getattr(route, "path", "-"), response.status_code, (time.monotonic() - begin) * 1000)
        return response

    @app.get("/{path:path}", include_in_schema=False)
    def web(path: str):
        """The built website. Unknown paths belong to its own router."""
        root = config.web_dist.resolve()
        file = (root / path).resolve()
        if path.startswith("api/") or not root.is_dir():
            raise HTTPException(404)
        if path and file.is_relative_to(root) and file.is_file():
            return FileResponse(file, headers={"Cache-Control": "public, max-age=31536000, immutable" if path.startswith("assets/") else "no-cache"})
        if Path(path).suffix:
            raise HTTPException(404)
        return FileResponse(root / "index.html", headers={"Cache-Control": "no-cache"})

    return app
