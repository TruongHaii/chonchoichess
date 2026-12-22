"""LCZero, Maia and Syzygy: unavailable with a reason until installed, and correct against stand-ins that speak their formats.

The tests at the end use real installations and are skipped, by name, when they are missing.
"""
import dataclasses
import os
from pathlib import Path
import stat
import sys
import time

import chess
from fastapi.testclient import TestClient
import httpx
import pytest

from app.analysis import optional
from app.main import create
from app.settings import Settings
from app.tools import adapters
from app.tools.base import Context, Request
from tests.conftest import ORIGIN, installed
from tests.fixtures import golden

API = "/api/v1"
FAKE = Path(__file__).parents[1] / "fixtures" / "fake_lc0.py"


@pytest.fixture
def lc0(tmp_path):
    binary = tmp_path / "lc0"
    binary.write_text(f'#!/bin/sh\nexec "{sys.executable}" "{FAKE}" "$@"\n')
    binary.chmod(binary.stat().st_mode | stat.S_IEXEC)
    weights = tmp_path / "net-791556.pb.gz"
    weights.write_bytes(b"network")
    maia = tmp_path / "maia"
    maia.mkdir()
    for level in (1100, 1500, 1900):
        (maia / f"maia-{level}.pb.gz").write_bytes(str(level).encode())
    return dict(lc0=str(binary), lc0_weights=weights, maia=maia)


def wait(client, reply):
    run = reply.json()
    while run["status"] in ("queued", "running"):
        time.sleep(.05)
        run = client.get(f"{API}/tool-runs/{run['id']}").json()
    return run


def reviewed(client, pgn=golden.MATE):
    game = client.post(f"{API}/games/import-pgn", json=dict(pgn=pgn)).json()["id"]
    client.app.state.jobs.wait(client.post(f"{API}/games/{game}/analyses", json={}).json()["id"])
    return game


def test_missing_engines_and_tables_say_why_and_where_to_start(config, provider, scripted):
    bare = dataclasses.replace(config, lc0=None, lc0_weights=None, maia=None, syzygy=())
    with TestClient(create(bare, transport=httpx.MockTransport(provider), make_engine=lambda: scripted), base_url=ORIGIN) as client:
        cards = {t["id"]: t for t in client.get(f"{API}/tools").json()["tools"]}
        assert {k: (cards[k]["available"], cards[k]["reason"]) for k in ("engine-comparison", "human-difficulty", "tablebase")} == dict(
            **{"engine-comparison": (False, "NO_LC0"), "human-difficulty": (False, "NO_LC0")}, tablebase=(False, "NO_TABLES"))
        assert cards["tablebase"]["setup"] == "docs/analysis/optional-engines.md"
        game = reviewed(client)
        refused = client.post(f"{API}/tools/engine-comparison/runs", json=dict(gameId=game)).json()
        assert refused["status"] == "unavailable" and refused["errorCode"] == "NO_LC0"


def test_a_network_is_needed_too(config, lc0):
    runtime = dict(settings=dataclasses.replace(config, lc0=lc0["lc0"], lc0_weights=None, maia=None))
    assert adapters.EngineComparison().availability(runtime).reason == "NO_LC0_NETWORK"
    assert adapters.HumanDifficulty().availability(runtime).reason == "NO_MAIA"


def test_the_lc0_wrapper_reads_search_and_policy(lc0):
    with optional.Lc0(lc0["lc0"], lc0["lc0_weights"]) as engine:
        assert engine.name == "Lc0 v0.32.1 fake net-791556.pb.gz"
        black = chess.Board("rnbqkbnr/pppp1ppp/8/4p3/3P4/8/PPP1PPPP/RNBQKBNR b KQkq - 0 2")
        found = engine.search(black, 50)
        assert found["best"] == "e5d4" and found["san"] == "exd4" and found["cp"] == -37 and found["wdl"] == [150, 450, 400]
        castle = chess.Board("r1bqk1nr/pppp1ppp/2n5/2b1p3/2B1P3/5N2/PPPP1PPP/RNBQK2R w KQkq - 4 4")
        policy = engine.policy(castle)
    assert "e1g1" in policy and "e1h1" not in policy  # LCZero writes castling as king takes rook
    assert set(policy) == {m.uci() for m in castle.legal_moves} and abs(sum(policy.values()) - 1) < 1e-9


def test_engine_comparison_keeps_both_engines_apart(config, provider, scripted, lc0):
    with TestClient(create(dataclasses.replace(config, **lc0), transport=httpx.MockTransport(provider), make_engine=lambda: scripted), base_url=ORIGIN) as client:
        game = reviewed(client)
        run = wait(client, client.post(f"{API}/tools/engine-comparison/runs", json=dict(gameId=game, settings=dict(nodes=10, limit=3))))
        assert run["status"] == "completed", run
        data = run["result"]["data"]
        assert len(data["positions"]) == 3 and data["engine"].startswith("Lc0") and data["network"] == "net-791556.pb.gz" and len(data["sha256"]) == 64
        assert [p["ply"] for p in data["positions"]] == sorted(p["ply"] for p in data["positions"])
        assert {m["name"] for m in run["result"]["metrics"]} == {"agreement", "positions", "outsideLines"}
        first = data["positions"][0]
        assert first["stockfishRank"] in (None, 1, 2, 3) and (first["stockfishRank"] == 1) == first["agree"] and "stockfishWdl" in first
        assert client.post(f"{API}/tools/engine-comparison/runs", json=dict(gameId=game, settings=dict(nodes=0))).status_code == 422


def test_maia_predicts_moves_at_the_nearest_level(config, provider, scripted, lc0):
    rated = golden.MATE.replace('[Event', '[WhiteElo "1460"]\n[BlackElo "2600"]\n[Event')
    with TestClient(create(dataclasses.replace(config, **lc0), transport=httpx.MockTransport(provider), make_engine=lambda: scripted), base_url=ORIGIN) as client:
        game = reviewed(client, rated)
        run = wait(client, client.post(f"{API}/tools/human-difficulty/runs", json=dict(gameId=game)))
        assert run["status"] == "partial", run  # Black's 2600 is above the networks, so only White's moves are predicted
        data = run["result"]["data"]
        assert data["sides"]["white"]["level"] == 1500 and data["sides"]["black"]["level"] is None and data["supported"] == [1000, 2000]
        last = data["moves"][-1]
        assert last["san"] == "Qxf7#" and last["level"] == 1500 and 0 < last["played"] <= 1 and last["human"][0]["probability"] >= last["human"][-1]["probability"]
        assert last["best"] is not None and last["difficulty"] == round(1 - last["bestProbability"], 4)
        assert set(data["networks"]) == {"1500"} and "PREDICTION_NOT_QUALITY" in run["result"]["warnings"]
        both = wait(client, client.post(f"{API}/tools/human-difficulty/runs", json=dict(gameId=game, settings=dict(rating=1120))))
        assert both["status"] == "completed" and {m["level"] for m in both["result"]["data"]["moves"]} == {1100}
        out = wait(client, client.post(f"{API}/tools/human-difficulty/runs", json=dict(gameId=game, settings=dict(rating=3000))))
        assert out["status"] == "unavailable" and out["errorCode"] == "OUT_OF_RANGE"
        plain = reviewed(client, golden.CASTLING)
        assert wait(client, client.post(f"{API}/tools/human-difficulty/runs", json=dict(gameId=plain)))["errorCode"] == "NO_RATING"


class Tables:
    """Stand-in Syzygy tables up to three pieces: the side with the queen wins in seven, anything else is a draw."""
    pieces = 3

    def __init__(self, folders):
        self.folders = folders

    def __enter__(self):
        return self

    def __exit__(self, *error):
        pass

    def probe(self, board):
        if board.castling_rights or chess.popcount(board.occupied) > 3:
            return None
        if not board.queens:
            return dict(wdl=0, dtz=0)
        mine = bool(board.pieces(chess.QUEEN, board.turn))
        if not mine and any(board.piece_type_at(m.to_square) == chess.QUEEN for m in board.legal_moves):
            return dict(wdl=0, dtz=0)  # the queen can be taken
        return dict(wdl=2 if mine else -2, dtz=7 if mine else -6)


def endgame(moves, fen="8/8/8/4k3/8/8/8/3QK3 w - - 0 1"):
    board, out = chess.Board(fen), []
    for n, san in enumerate(moves.split(), 1):
        move = board.parse_san(san)
        out.append(dict(ply=n, side="white" if board.turn else "black", san=san, uci=move.uci(), fenBefore=board.fen()))
        board.push(move)
    tool = adapters.Tablebase(tables=Tables)
    return tool.run(Request(game_id="g"), Context(game={}, moves=tuple(out), review=None, results={}, settings=tool.metadata.settings,
                                                  runtime=dict(settings=Settings(syzygy=(Path("tables"),)))))


def test_the_tablebase_finds_where_the_result_changed():
    result = endgame("Qd4+ Kxd4")
    first = result.data["positions"][0]
    assert (first["result"], first["played"], first["changed"]) == ("win", "draw", True)  # the queen is given away
    assert "Qd4+" not in first["best"] and first["best"]
    assert result.data["changes"] == dict(white=1, black=0) and result.evidence[0].feature == "win->draw"
    kept = endgame("Qd2 Kf5")
    assert kept.data["changes"] == dict(white=0, black=0)
    assert endgame("e4", fen=chess.STARTING_FEN).reason == "NOT_COVERED"


class SlowTables(Tables):
    """Each side keeps its result, but the defender needs eight half-moves to a reset after any quiet move."""

    def probe(self, board):
        found = super().probe(board)
        if found and found["wdl"] == -2:
            return dict(wdl=-2, dtz=-8)
        return found


def test_a_quiet_move_near_the_fifty_move_limit_can_turn_a_win_into_a_draw():
    """92 half-moves without a capture: 7 more win in time, but after a quiet move the win needs 8 more from 93."""
    board = chess.Board("8/8/8/4k3/8/8/8/3QK3 w - - 92 60")
    move = board.parse_san("Qd2")
    tool = adapters.Tablebase(tables=SlowTables)
    result = tool.run(Request(game_id="g"), Context(game={}, moves=(dict(ply=1, side="white", san="Qd2", uci=move.uci(), fenBefore=board.fen()),), review=None,
                                                     results={}, settings=tool.metadata.settings, runtime=dict(settings=Settings(syzygy=(Path("tables"),)))))
    verdict = result.data["positions"][0]
    assert (verdict["practical"], verdict["playedPractical"], verdict["changed"]) == ("win", "draw", True)


def test_the_fifty_move_rule_turns_a_far_win_into_a_draw():
    assert adapters._practical(2, 7, 90) == "win" and adapters._practical(2, 15, 90) == "draw" and adapters._practical(1, 3, 0) == "draw"


def test_tables_are_found_by_their_files(tmp_path):
    (tmp_path / "KQvK.rtbw").write_bytes(b"")
    (tmp_path / "KRPvKR.rtbw").write_bytes(b"")
    (tmp_path / "notes.txt").write_text("")
    files = optional.table_files((tmp_path, tmp_path / "missing"))
    assert sorted(p.name for p in files) == ["KQvK.rtbw", "KRPvKR.rtbw"] and optional.table_pieces(files) == 5
    assert adapters.Tablebase().availability(dict(settings=Settings(syzygy=(tmp_path,)))).available


INSTALLED = installed()  # real engines, networks and tables only with CHESS_LAB_TEST_OPTIONAL=1


def test_optional_paths_of_this_mac_are_used_only_on_request(monkeypatch, tmp_path):
    monkeypatch.setenv("CHESS_LAB_SYZYGY", str(tmp_path))
    monkeypatch.setenv("CHESS_LAB_LC0_WEIGHTS", str(tmp_path / "net.pb.gz"))
    monkeypatch.delenv("CHESS_LAB_TEST_OPTIONAL", raising=False)
    plain = installed()
    assert (plain.lc0, plain.lc0_weights, plain.maia, plain.syzygy) == (None, None, None, ())
    monkeypatch.setenv("CHESS_LAB_TEST_OPTIONAL", "1")
    assert installed().syzygy == (tmp_path,)


@pytest.mark.skipif(not INSTALLED.lc0 or not INSTALLED.lc0_weights, reason="LCZero or its network is not installed")
def test_real_lczero_searches_a_position():
    """LCZero is not installed on this computer (brew install lc0, then CHESS_LAB_LC0_WEIGHTS)."""
    with optional.Lc0(INSTALLED.lc0, INSTALLED.lc0_weights) as engine:
        found = engine.search(chess.Board(), 50)
    assert chess.Move.from_uci(found["best"]) in chess.Board().legal_moves


@pytest.mark.skipif(not INSTALLED.lc0 or not optional.maia_nets(INSTALLED.maia), reason="LCZero or the Maia networks are not installed")
def test_real_maia_gives_a_policy():
    """Maia is not installed on this computer (CHESS_LAB_MAIA, a folder with maia-1100.pb.gz to maia-1900.pb.gz)."""
    nets = optional.maia_nets(INSTALLED.maia)
    with optional.Lc0(INSTALLED.lc0, nets[min(nets)]) as engine:
        policy = engine.policy(chess.Board())
    assert len(policy) == 20 and abs(sum(policy.values()) - 1) < 1e-6


@pytest.mark.skipif(not optional.table_files(INSTALLED.syzygy), reason="No Syzygy tables are installed")
def test_real_tables_know_a_basic_win():
    """No Syzygy tables are installed on this computer (CHESS_LAB_SYZYGY, a folder with at least KQvK.rtbw and .rtbz)."""
    with optional.Tables(INSTALLED.syzygy) as tables:
        assert tables.probe(chess.Board("8/8/8/4k3/8/8/8/3QK3 w - - 0 1"))["wdl"] == 2
