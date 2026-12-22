"""A complete app on a temporary database, with a scripted engine and a stand-in for Chess.com."""
from __future__ import annotations

import dataclasses
import os
import json
import threading

import chess
from fastapi.testclient import TestClient
import httpx
import pytest

from app.analysis.engine import Cancelled, EngineFailed, Line, Search
from app.analysis.scoring import Eval
from app.main import create
from app.settings import Settings
from tests.fixtures import golden

ORIGIN = "http://127.0.0.1:8100"


class ScriptedEngine:
    """Material count as evaluation. Deterministic, and can wait, fail or be watched by a test."""
    name = "Scripted 1"

    def __init__(self, hold: threading.Event | None = None, failures: int = 0):
        self.hold, self.failures, self.open, self.starts, self.calls = hold, failures, 0, 0, []

    def start(self):
        self.open, self.starts = 1, self.starts + 1

    def close(self):
        self.open = 0

    def value(self, board: chess.Board) -> Eval:
        if board.is_checkmate():
            return Eval("mate", mateWhite=-1 if board.turn else 1, depth=8, nodes=100)
        worth = {1: 100, 2: 300, 3: 310, 4: 500, 5: 900, 6: 0}
        total = sum(worth[p.piece_type] * (1 if p.color else -1) for p in board.piece_map().values())
        return Eval("cp", whiteCp=total, depth=8, nodes=100)

    def search(self, board, budget, multipv=1, root=None, cancelled=lambda: False):
        while self.hold and not self.hold.wait(.02):
            if cancelled():
                raise Cancelled
        self.calls.append((board.fen(), budget, multipv, root))
        if self.failures:
            self.failures -= 1
            raise EngineFailed("scripted")
        lines = []
        for move in root or sorted(board.legal_moves, key=lambda m: m.uci()):
            board.push(move)
            lines.append(Line(move, self.value(board), (move,)))
            board.pop()
        sign = 1 if board.turn else -1
        lines.sort(key=lambda line: -sign * (line.eval.whiteCp if line.eval.kind == "cp" else 9999 * line.eval.mateWhite))
        return Search(tuple(lines[:multipv]), budget.depth, 100, 1, budget.depth)


class ChessCom:
    """Answers like the public API. `games` maps months to game lists, `script` overrides the next answers."""

    def __init__(self, name="alpha"):
        self.name, self.games, self.requests, self.script, self.offline = name, {}, [], [], False

    def add(self, month: str, *games: dict) -> None:
        self.games.setdefault(month, []).extend(games)

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if self.offline:
            raise httpx.ConnectError("offline")
        if self.script and (answer := self.script.pop(0)):
            return answer
        path, base = request.url.path, f"/pub/player/{self.name}"
        if path == base:
            return self.reply(request, dict(username=self.name, url=f"https://www.chess.com/member/{self.name.title()}", status="basic", name="A. Fixture", followers=3))
        if path == base + "/games/archives":
            return self.reply(request, dict(archives=[f"https://api.chess.com{base}/games/{m.replace('-', '/')}" for m in sorted(self.games)] + [
                f"https://evil.example{base}/games/2020/01", f"https://api.chess.com/pub/player/other/games/2020/02"]))
        for month, games in self.games.items():
            if path == f"{base}/games/{month.replace('-', '/')}":
                return self.reply(request, dict(games=games))
        return httpx.Response(404, json=dict(code=0, message="not found"))

    @staticmethod
    def reply(request, data) -> httpx.Response:
        tag = f'W/"{abs(hash(json.dumps(data, sort_keys=True)))}"'
        headers = {"ETag": tag, "Last-Modified": "Thursday, 10-Dec-2026 06:22:44 GMT+0000", "Cache-Control": "public, max-age=0"}
        return httpx.Response(304, headers=headers) if request.headers.get("If-None-Match") == tag else httpx.Response(200, headers=headers, json=data)


def provider_game(number: int, pgn: str = golden.RESIGNED, white="Alpha", black="Beta", results=("resigned", "win"), end=1_767_300_000, **changes) -> dict:
    return dict(url=f"https://www.chess.com/game/live/{number}", uuid=f"uuid-{number}", pgn=pgn, end_time=end + number, time_class="blitz", time_control="180", rated=True, rules="chess",
                white=dict(username=white, rating=1500 + number, result=results[0]), black=dict(username=black, rating=1400 + number, result=results[1])) | changes


@pytest.fixture
def provider():
    return ChessCom()


@pytest.fixture
def scripted():
    return ScriptedEngine()


def installed() -> Settings:
    """This Mac's LCZero, Maia and Syzygy paths only with CHESS_LAB_TEST_OPTIONAL=1, so the ordinary tests never open or start them."""
    if os.environ.get("CHESS_LAB_TEST_OPTIONAL") == "1":
        return Settings()
    return dataclasses.replace(Settings(), lc0=None, lc0_weights=None, maia=None, syzygy=())


@pytest.fixture
def config(tmp_path):
    return dataclasses.replace(installed(), database=tmp_path / "lab.sqlite", port=8100, web_port=5273, web_dist=tmp_path / "dist", queue=3, coach_model=None)


@pytest.fixture
def waits():
    return []


@pytest.fixture
def client(config, provider, scripted, waits):
    with TestClient(create(config, transport=httpx.MockTransport(provider), make_engine=lambda: scripted, sleep=waits.append), base_url=ORIGIN) as running:
        yield running


@pytest.fixture
def imported(client):
    def add(pgn: str = golden.MATE) -> str:
        reply = client.post("/api/v1/games/import-pgn", json=dict(pgn=pgn))
        assert reply.is_success, reply.text
        return reply.json()["id"]
    return add


@pytest.fixture
def reviewed(client, imported):
    def run(pgn: str = golden.MATE, **options) -> dict:
        begun = client.post(f"/api/v1/games/{imported(pgn)}/analyses", json=options).json()
        client.app.state.jobs.wait(begun["id"])
        return client.get(f"/api/v1/analyses/{begun['id']}").json()
    return run
