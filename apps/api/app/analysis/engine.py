"""One native UCI engine process. It always stops: by budget, by cancel, by watchdog or on close."""
from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
import hashlib
import os
from pathlib import Path
import threading
import time
from typing import Callable

import chess
import chess.engine

from ..errors import AppError
from .scoring import Eval


class Cancelled(Exception):
    pass


class EngineFailed(Exception):
    """The process died or ignored its budget. The caller may start it again."""


@dataclass(frozen=True)
class Budget:
    depth: int
    seconds: float


@dataclass(frozen=True)
class Line:
    move: chess.Move
    eval: Eval
    pv: tuple[chess.Move, ...]


@dataclass(frozen=True)
class Search:
    lines: tuple[Line, ...]
    depth: int | None
    nodes: int | None
    ms: int
    target: int


@lru_cache(maxsize=4)
def _digest(path: str, size: int, changed: int) -> str:
    with open(path, "rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def fingerprint(path: str | None) -> str:
    """The network is built into the binary, so one hash covers both."""
    if not path or not os.access(path, os.X_OK):
        raise AppError("ENGINE_UNAVAILABLE", 503, "Stockfish was not found. Install it with: brew install stockfish", True)
    info = Path(path).resolve().stat()
    return _digest(str(Path(path).resolve()), info.st_size, info.st_mtime_ns)


def evaluation(info: dict) -> Eval:
    score = info.get("score")
    if score is None:
        return Eval("unavailable", reason="NO_SCORE")
    bound = "lower" if info.get("lowerbound") else "upper" if info.get("upperbound") else "exact-or-unspecified"
    if not score.turn:  # UCI speaks for the side to move. Seen from White, at least +1 for Black is at most -1
        bound = {"lower": "upper", "upper": "lower"}.get(bound, bound)
    wdl = info.get("wdl")  # per mille, only when the engine reports it
    white, common = score.white(), dict(depth=info.get("depth"), nodes=info.get("nodes"), bound=bound, wdl=[(w := wdl.white()).wins, w.draws, w.losses] if wdl else None)
    if white.is_mate():
        return Eval("mate", mateWhite=white.mate(), **common)
    return Eval("cp", whiteCp=white.score(), **common)


def legal(board: chess.Board, moves, size: int = 16) -> tuple[chess.Move, ...]:
    """The legal beginning of a line, checked on a copy."""
    copy, good = board.copy(stack=False), []
    for move in list(moves)[:size]:
        if move not in copy.legal_moves:
            break
        copy.push(move)
        good.append(move)
    return tuple(good)


class Engine:
    def __init__(self, path: str, threads: int, hash_mb: int):
        self.path, self._options, self._process, self._game = path, {"Threads": threads, "Hash": hash_mb, "UCI_ShowWDL": True}, None, None
        self.name = ""

    def __enter__(self) -> "Engine":
        self.start()
        return self

    def __exit__(self, *_) -> None:
        self.close()

    def start(self) -> None:
        self.close()
        try:
            self._process = chess.engine.SimpleEngine.popen_uci([self.path], timeout=15)
            self._process.configure({k: v for k, v in self._options.items() if k in self._process.options})
        except (chess.engine.EngineError, OSError, TimeoutError) as error:
            self.close()
            raise EngineFailed(str(error)) from error
        self.name, self._game = self._process.id.get("name", "unknown engine"), object()

    def search(self, board: chess.Board, budget: Budget, multipv: int = 1, root: list[chess.Move] | None = None,
               cancelled: Callable[[], bool] = lambda: False) -> Search:
        """`board` keeps its move history, so the engine sees repetitions."""
        if self._process is None:
            raise EngineFailed("not running")
        begin, process = time.monotonic(), self._process
        count = min(multipv, len(root) if root else board.legal_moves.count())
        stuck = threading.Timer(budget.seconds + 5, self._kill)
        stuck.daemon = True
        stuck.start()
        done, watch = threading.Event(), None
        try:
            with process.analysis(board, chess.engine.Limit(depth=budget.depth, time=budget.seconds), multipv=count, game=self._game, root_moves=root) as running:
                # A cancel or the job's deadline is noticed while the engine is silent too: it is asked to stop,
                # and killed if it does not, instead of holding the worker until the watchdog above.
                watch = threading.Thread(target=self._watch, args=(running, cancelled, done), daemon=True)
                watch.start()
                for _ in running:
                    if cancelled():
                        raise Cancelled
                infos = [info for info in running.multipv if info.get("pv")]
        except (chess.engine.EngineError, TimeoutError, OSError) as error:
            if cancelled():
                raise Cancelled from error
            raise EngineFailed(str(error) or type(error).__name__) from error
        finally:
            done.set()
            stuck.cancel()
            if watch is not None:
                watch.join()
        if cancelled():
            raise Cancelled
        lines = tuple(Line(pv[0], evaluation(info), pv) for info in infos if (pv := legal(board, info["pv"])))
        if not lines:
            raise EngineFailed("no legal line")
        return Search(lines, infos[0].get("depth"), infos[0].get("nodes"), round((time.monotonic() - begin) * 1000), budget.depth)

    def _watch(self, running, cancelled: Callable[[], bool], done: threading.Event) -> None:
        while not done.wait(.1):
            if cancelled():
                running.stop()
                if not done.wait(2):
                    self._kill()
                return

    def _kill(self) -> None:
        process = self._process
        if process is not None:
            try:
                process.transport.kill()
            except (ProcessLookupError, AttributeError):
                pass

    def close(self) -> None:
        process, self._process = self._process, None
        if process is None:
            return
        try:
            process.quit()
        except (chess.engine.EngineError, TimeoutError, OSError):
            pass
        finally:
            try:
                process.transport.kill()
            except (ProcessLookupError, AttributeError):
                pass
            process.close()
