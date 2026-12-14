"""Jobs with a scripted engine, and the same path with the installed Stockfish."""
import contextlib
import dataclasses
import json
import os
import shutil
import sqlite3
import subprocess
import threading
import time

import chess
import chess.engine
import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy.exc import OperationalError

from app.analysis.engine import Budget, Cancelled, Engine, EngineFailed, evaluation
from app.db.models import AnalysisRun
from app.main import create
from app.services.jobs import KEEP_EVENTS
from app.settings import find_engine
from tests.conftest import ORIGIN, ScriptedEngine, provider_game
from tests.engines import recorded, running, started
from tests.fixtures import golden

API = "/api/v1"
real = pytest.mark.skipif(not find_engine(), reason="Stockfish is not installed")


def begin(client, game, **body):
    return client.post(f"{API}/games/{game}/analyses", json=body)


def stream(client, run, after=0, headers=None):
    with client.stream("GET", f"{API}/analyses/{run}/events?after={after}", headers=headers) as reply:
        assert reply.headers["content-type"].startswith("text/event-stream")
        return [json.loads(line[6:]) for line in reply.iter_lines() if line.startswith("data: ")]


def test_run_to_completion_then_cache(client, imported, scripted):
    game = imported()
    first = begin(client, game)
    assert (first.status_code, first.json()["cacheHit"]) == (202, False)
    events = stream(client, first.json()["id"])
    assert [e["seq"] for e in events] == list(range(1, len(events) + 1)) and events[-1]["type"] == "completed"
    data = client.get(f"{API}/analyses/{first.json()['id']}").json()
    assert (data["status"], len(data["moves"]), data["summary"]["coverage"]["total"], data["lastSeq"]) == ("completed", 7, 7, len(events))
    assert [m for m in data["moves"]] == [e["payload"] for e in events if e["type"] == "move"]
    assert scripted.open == 0
    again = begin(client, game)
    assert (again.status_code, again.json()["cacheHit"], again.json()["id"]) == (200, True, first.json()["id"])
    assert begin(client, game, preset="quick").json()["id"] != first.json()["id"]
    forced = begin(client, game, force=True).json()
    assert forced["id"] != first.json()["id"] and not forced["cacheHit"]
    client.app.state.jobs.wait(forced["id"])
    assert client.get(f"{API}/analyses/{first.json()['id']}").status_code == 200
    assert client.get(f"{API}/games/{game}").json()["game"]["review"] == "completed"


def test_reconnect_continues_without_gaps_or_repeats(client, reviewed):
    run = reviewed()
    everything = stream(client, run["id"])
    assert stream(client, run["id"], after=5) == everything[5:]
    assert stream(client, run["id"], headers={"Last-Event-ID": "7"}) == everything[7:]


@pytest.fixture
def held(config, provider):
    """The engine waits until the test lets it go."""
    gate = threading.Event()
    engine = ScriptedEngine(gate)
    with TestClient(create(config, transport=httpx.MockTransport(provider), make_engine=lambda: engine), base_url=ORIGIN) as client:
        yield client, engine, gate
        gate.set()


def add(client, text):
    return client.post(f"{API}/games/import-pgn", json=dict(pgn=text)).json()["id"]


def test_repeated_clicks_share_one_job_and_the_queue_is_bounded(held):
    client, _, gate = held
    first = add(client, golden.MATE)
    ids = {begin(client, first).json()["id"] for _ in range(4)}
    assert len(ids) == 1
    while client.get(f"{API}/analyses/{next(iter(ids))}").json()["status"] != "running":
        time.sleep(.01)
    others = [begin(client, add(client, text)) for text in (golden.TIMEOUT, golden.CASTLING, golden.EN_PASSANT, golden.STALEMATE)]
    assert [r.status_code for r in others] == [202, 202, 202, 429] and others[-1].json()["error"]["code"] == "QUEUE_FULL"
    gate.set()
    assert {client.app.state.jobs.wait(r.json()["id"]) for r in others[:3]} == {"completed"}


def test_other_reviews_never_push_out_the_events_of_a_running_one(held):
    client, _, gate = held
    run = begin(client, add(client, golden.MATE)).json()["id"]
    while client.get(f"{API}/analyses/{run}").json()["status"] != "running":
        time.sleep(.01)
    other = add(client, golden.TIMEOUT)
    for _ in range(KEEP_EVENTS + 5):
        client.post(f"{API}/analyses/{begin(client, other).json()['id']}/cancel")
    seen = client.get(f"{API}/analyses/{run}").json()["lastSeq"]
    assert seen >= 2
    gate.set()
    assert client.app.state.jobs.wait(run) == "completed"
    assert [e["seq"] for e in stream(client, run)][0] == 1 and stream(client, run, after=seen)[0]["seq"] == seen + 1
    assert len(client.app.state.jobs._events) <= KEEP_EVENTS


def test_cancel_running_and_waiting(held):
    client, engine, gate = held
    running, waiting = (begin(client, add(client, text)).json()["id"] for text in (golden.MATE, golden.TIMEOUT))
    while client.get(f"{API}/analyses/{running}").json()["status"] != "running":
        time.sleep(.01)
    assert client.post(f"{API}/analyses/{waiting}/cancel").json()["status"] == "cancelled"
    client.post(f"{API}/analyses/{running}/cancel")
    assert client.app.state.jobs.wait(running, 5) == "cancelled"
    assert client.post(f"{API}/analyses/{running}/cancel").json()["status"] == "cancelled"  # safe to repeat
    assert engine.open == 0 and stream(client, running)[-1]["type"] == "cancelled"
    gate.set()
    again = begin(client, client.get(f"{API}/analyses/{running}").json()["gameId"]).json()
    assert again["id"] != running and client.app.state.jobs.wait(again["id"]) == "completed"
    assert client.post(f"{API}/analyses/unknown/cancel").status_code == 404


def test_shutdown_stops_work_and_a_crash_is_reported_after_restart(config, provider):
    def app(engine):
        return TestClient(create(config, transport=httpx.MockTransport(provider), make_engine=lambda: engine), base_url=ORIGIN)
    with app(ScriptedEngine(threading.Event())) as client:
        game = add(client, golden.MATE)
        run = begin(client, game).json()["id"]
        while client.get(f"{API}/analyses/{run}").json()["status"] != "running":
            time.sleep(.01)
    with app(ScriptedEngine()) as client:
        assert client.get(f"{API}/analyses/{run}").json()["status"] == "cancelled"
        with client.app.state.factory.begin() as db:
            db.get(AnalysisRun, run).status = "running"  # as a killed process would leave it
    with app(ScriptedEngine()) as client:
        data = client.get(f"{API}/analyses/{run}").json()
        assert (data["status"], data["errorCode"]) == ("failed", "INTERRUPTED")
        assert stream(client, run)[-1]["type"] == "failed"  # events are gone, the final state is not
        new = begin(client, game).json()["id"]
        assert new != run and client.app.state.jobs.wait(new) == "completed"


def test_partial_results_stay_and_are_marked(client, imported, scripted):
    seen = []
    original = scripted.search

    def limited(*args, **options):
        seen.append(1)
        if len(seen) > 4:
            raise EngineFailed("gone")
        return original(*args, **options)
    scripted.search = limited
    run = begin(client, imported()).json()["id"]
    assert client.app.state.jobs.wait(run) == "failed"
    data = client.get(f"{API}/analyses/{run}").json()
    assert data["errorCode"] == "ENGINE_FAILED" and 0 < len(data["moves"]) < 7
    assert data["summary"]["provisional"] is True and data["summary"]["coverage"]["total"] == 7
    assert client.get(f"{API}/games/{data['gameId']}").json()["latestRunId"] == run
    scripted.search = original
    again = begin(client, data["gameId"]).json()
    assert not again["cacheHit"] and client.app.state.jobs.wait(again["id"]) == "completed"


def test_job_time_limit(config, provider):
    short = dataclasses.replace(config, job_seconds=1)
    with TestClient(create(short, transport=httpx.MockTransport(provider), make_engine=lambda: ScriptedEngine(threading.Event())), base_url=ORIGIN) as client:
        run = begin(client, add(client, golden.MATE)).json()["id"]
        assert client.app.state.jobs.wait(run, 10) == "failed"
        assert client.get(f"{API}/analyses/{run}").json()["errorCode"] == "JOB_TIMEOUT"


def test_missing_engine_is_explained(config, provider, tmp_path):
    with TestClient(create(dataclasses.replace(config, engine=str(tmp_path / "none")), transport=httpx.MockTransport(provider)), base_url=ORIGIN) as client:
        health = client.get(f"{API}/health").json()
        assert (health["status"], health["engine"]) == ("degraded", dict(available=False, version=None, reason="ENGINE_UNAVAILABLE"))
        reply = begin(client, add(client, golden.MATE))
        assert (reply.status_code, reply.json()["error"]["code"]) == (503, "ENGINE_UNAVAILABLE")


@real
def test_stockfish_reviews_a_game(config, provider, tmp_path):
    engine, notes = recorded(config.engine, tmp_path)
    with TestClient(create(dataclasses.replace(config, engine=engine), transport=httpx.MockTransport(provider)), base_url=ORIGIN) as client:
        assert "Stockfish" in client.get(f"{API}/health").json()["engine"]["version"]
        game = add(client, golden.CASTLING)
        run = begin(client, game, preset="quick").json()["id"]
        assert client.app.state.jobs.wait(run, 120) == "completed"
        data = client.get(f"{API}/analyses/{run}").json()
        assert [m["ply"] for m in data["moves"]] == list(range(1, 13))
        assert len([data["moves"][0]["positionBefore"], *(m["positionAfter"] for m in data["moves"])]) == 13
        assert data["summary"]["white"]["moves"] == data["summary"]["black"]["moves"] == 6
        for move in data["moves"]:
            board = chess.Board(move["fenBefore"])
            assert move["played"]["uci"] == move["uci"] and move["best"]["eval"]["nodes"]
            for line in [move["best"], move["played"], *move["candidates"]]:
                copy = board.copy()
                for uci, san in zip(line["pv"], line["pvSan"], strict=True):
                    assert copy.san(chess.Move.from_uci(uci)) == san
                    copy.push_uci(uci)
        assert "Stockfish" in data["engine"]["name"] and len(data["engine"]["fingerprint"]) == 64
        assert begin(client, game, preset="quick").json()["cacheHit"] is True
        assert all(len(m["positionAfter"]["wdl"]) == 3 for m in data["moves"][:-1])  # Stockfish reports WDL for every searched position
        # Every review tool gives a real result on this review, and none of them changes it.
        for tool in ("centipawn-loss", "win-chance", "accuracy", "candidate-lines", "critical-moments", "expected-points"):
            done = client.post(f"{API}/tools/{tool}/runs", json=dict(gameId=game)).json()
            assert done["status"] == "completed" and done["reviewId"] == run and done["result"]["metrics"], (tool, done)
        lines = client.post(f"{API}/tools/candidate-lines/runs", json=dict(gameId=game, ply=5)).json()["result"]["data"]
        assert lines["lines"] and lines["played"]["san"] == data["moves"][4]["san"] and lines["depth"]
        assert client.get(f"{API}/analyses/{run}").json() == data
    assert started(notes) and not running(notes)


@real
def test_stockfish_mates_and_signs():
    with Engine(find_engine(), 1, 16) as engine:
        for fen, mate in (("6k1/5ppp/8/8/8/8/8/R5K1 w - - 0 1", 1), ("r5k1/8/8/8/8/8/5PPP/6K1 b - - 0 1", -1)):
            line = engine.search(chess.Board(fen), Budget(10, 5)).lines[0]
            assert (line.eval.kind, line.eval.mateWhite, line.eval.whiteCp) == ("mate", mate, None)
        up = "4k3/8/8/8/8/8/8/Q3K3 {} - - 0 1"
        assert all(engine.search(chess.Board(up.format(side)), Budget(8, 5)).lines[0].eval.kind in ("cp", "mate") for side in "wb")
        assert len(engine.search(chess.Board("7k/8/6K1/8/8/8/8/R7 b - - 0 1"), Budget(6, 5), multipv=3).lines) == 1  # never more lines than legal moves


@real
def test_stockfish_stops_on_cancel_and_after_a_crash(tmp_path):
    command, notes = recorded(find_engine(), tmp_path)
    engine = Engine(command, 1, 16)
    engine.start()
    assert len(running(notes)) == 1
    begun, flag = time.monotonic(), threading.Event()
    threading.Timer(.5, flag.set).start()
    with pytest.raises(Cancelled):
        engine.search(chess.Board(), Budget(60, 60), cancelled=flag.is_set)
    assert time.monotonic() - begun < 10
    assert engine.search(chess.Board(), Budget(5, 5)).lines  # still usable
    threading.Timer(.3, engine._kill).start()
    with pytest.raises(EngineFailed):
        engine.search(chess.Board(), Budget(60, 60))
    engine.start()
    assert engine.search(chess.Board(), Budget(5, 5)).lines
    engine.close()
    assert len(started(notes)) >= 2 and not running(notes)


def test_hanging_engine_is_killed(tmp_path):
    """An engine that answers the handshake and then ignores its budget."""
    script = tmp_path / "stuck"
    script.write_text("#!/bin/sh\nwhile read line; do case $line in uci) echo uciok;; isready) echo readyok;; quit) exit;; esac; done\n")
    script.chmod(0o755)
    assert shutil.which("sh")
    engine = Engine(str(script), 1, 16)
    engine.start()
    begun = time.monotonic()
    with pytest.raises(EngineFailed):
        engine.search(chess.Board(), Budget(5, .1))
    assert time.monotonic() - begun < 12
    engine.close()


def test_a_stalled_engine_gives_way_to_a_cancel_or_deadline_at_once(tmp_path):
    """The deadline of a job is checked while the engine is silent, not only when it speaks."""
    script = tmp_path / "stuck"
    script.write_text("#!/bin/sh\nwhile read line; do case $line in uci) echo uciok;; isready) echo readyok;; quit) exit;; esac; done\n")
    script.chmod(0o755)
    engine = Engine(str(script), 1, 16)
    engine.start()
    begun, flag = time.monotonic(), threading.Event()
    threading.Timer(.3, flag.set).start()
    with pytest.raises(Cancelled):
        engine.search(chess.Board(), Budget(60, 60), cancelled=flag.is_set)
    assert time.monotonic() - begun < 5  # not the 65 seconds of the watchdog
    engine.close()


def test_deleting_the_game_ends_its_running_review(client, scripted, caplog):
    scripted.hold = threading.Event()
    game = client.post("/api/v1/games/import-pgn", json=dict(pgn=golden.MATE)).json()["id"]
    run = client.post(f"/api/v1/games/{game}/analyses", json={}).json()["id"]
    jobs = client.app.state.jobs
    while not scripted.open:
        time.sleep(.01)
    assert client.delete(f"/api/v1/games/{game}").json() == {"deleted": 1}
    scripted.hold.set()
    for _ in range(300):
        if (kinds := [e["type"] for e in jobs.events(run, 0)])[-1] == "cancelled":
            break
        time.sleep(.01)
    assert kinds[-1] == "cancelled" and not scripted.open
    assert not [r for r in caplog.records if r.levelname == "ERROR"]
    again = client.post("/api/v1/games/import-pgn", json=dict(pgn=golden.MATE)).json()["id"]
    assert jobs.wait(client.post(f"/api/v1/games/{again}/analyses", json={}).json()["id"]) == "completed"


def test_the_same_text_as_another_game_has_its_own_review(client, provider):
    provider.add("2026-01", provider_game(1))
    client.post(f"{API}/players/import", json=dict(username="alpha"))
    theirs = client.get(f"{API}/players/alpha/games").json()["items"][0]["id"]
    mine = add(client, client.get(f"{API}/games/{theirs}").json()["pgn"])
    assert mine != theirs
    for game in (theirs, mine):
        run = begin(client, game).json()
        client.app.state.jobs.wait(run["id"])
        assert client.get(f"{API}/games/{game}").json()["latestRunId"] == run["id"]
        assert begin(client, game).json()["cacheHit"] is True


def test_an_incomplete_review_is_provisional_and_not_reused(client, imported, scripted):
    """The restricted search of one played move fails. Every position still has an evaluation."""
    original = scripted.search

    def failing(board, budget, multipv=1, root=None, cancelled=lambda: False):
        if root and board.ply() == 2:
            raise EngineFailed("scripted")
        return original(board, budget, multipv, root, cancelled)
    scripted.search = failing
    game = imported()
    first = begin(client, game).json()["id"]
    assert client.app.state.jobs.wait(first) == "completed"
    summary = client.get(f"{API}/analyses/{first}").json()["summary"]
    assert summary["white"]["pending"] == 1 and summary["coverage"]["scored"] == summary["coverage"]["total"]
    assert summary["provisional"] is True
    scripted.search = original
    second = begin(client, game).json()
    assert second["cacheHit"] is False and second["id"] != first
    client.app.state.jobs.wait(second["id"])
    assert begin(client, game).json() == dict(id=second["id"], gameId=game, status="completed", cacheHit=True)


def test_a_review_that_never_began_is_still_reported(client, imported, scripted):
    game = imported()
    detail = lambda: client.get(f"{API}/games/{game}").json()
    assert detail()["failedRun"] is None
    start, scripted.start = scripted.start, lambda: (_ for _ in ()).throw(EngineFailed("no engine"))
    broken = begin(client, game).json()["id"]
    assert client.app.state.jobs.wait(broken) == "failed"
    assert (detail()["latestRunId"], detail()["failedRun"]) == (None, dict(id=broken, errorCode="ENGINE_FAILED"))
    scripted.start = start
    good = begin(client, game).json()["id"]
    client.app.state.jobs.wait(good)
    assert (detail()["latestRunId"], detail()["failedRun"]) == (good, None)
    scripted.start = lambda: (_ for _ in ()).throw(EngineFailed("no engine"))
    broken = begin(client, game, force=True).json()["id"]
    client.app.state.jobs.wait(broken)
    assert (detail()["latestRunId"], detail()["failedRun"]["id"]) == (good, broken)


def test_the_worker_survives_a_full_disk(client, imported, scripted, monkeypatch):
    """Nothing can be written for a while: not the results, not the failure, not the next claim."""
    jobs, game = client.app.state.jobs, imported()
    monkeypatch.setattr("app.services.jobs.RETRY", .05, raising=False)
    real, full, refused = jobs._factory.begin, threading.Event(), []

    @contextlib.contextmanager
    def begin_or_fail():
        if full.is_set() and threading.current_thread() is jobs._thread:
            refused.append(1)
            raise OperationalError("INSERT", {}, sqlite3.OperationalError("database or disk is full"))
        with real() as db:
            yield db
    monkeypatch.setattr(jobs._factory, "begin", begin_or_fail, raising=False)
    original = scripted.search

    def search(board, *args, **options):
        if board.ply() == 3 and not refused:
            full.set()
        return original(board, *args, **options)
    scripted.search = search
    first = begin(client, game).json()["id"]
    for _ in range(300):
        if len(refused) >= 5:
            break
        time.sleep(.01)
    assert jobs._thread.is_alive() and len(refused) >= 5
    second = begin(client, add(client, golden.CASTLING)).json()["id"]
    time.sleep(.2)
    assert client.get(f"{API}/analyses/{second}").json()["status"] == "queued"
    full.clear()
    assert jobs.wait(second, 10) == "completed"
    data = client.get(f"{API}/analyses/{first}").json()
    assert (data["status"], data["errorCode"]) == ("failed", "INTERNAL") and data["moves"]
    assert stream(client, first)[-1]["type"] == "failed"
    assert jobs.wait(begin(client, game).json()["id"], 10) == "completed"


@pytest.mark.parametrize("turn, given, white", [(chess.WHITE, "lowerbound", "lower"), (chess.BLACK, "lowerbound", "upper"), (chess.BLACK, "upperbound", "lower"), (chess.WHITE, "upperbound", "upper")])
def test_bounds_are_from_whites_side_like_the_number(turn, given, white):
    found = evaluation(dict(score=chess.engine.PovScore(chess.engine.Cp(100), turn), **{given: True}))
    assert (found.whiteCp, found.bound) == (100 if turn else -100, white)


def test_a_process_number_alone_is_never_an_engine(tmp_path):
    _, notes = recorded("/usr/bin/true", tmp_path)
    (notes / f"engine-{os.getpid()}").touch()  # macOS gave the number of an old engine to this program
    assert started(notes) == [os.getpid()] and running(notes) == []


def test_a_client_that_has_everything_is_told_to_stop(client, reviewed):
    run = reviewed()
    last = len(stream(client, run["id"]))
    for after in (last, last + 5):
        reply = client.get(f"{API}/analyses/{run['id']}/events", headers={"Last-Event-ID": str(after)}, timeout=5)
        assert (reply.status_code, reply.content) == (204, b"")  # an EventSource does not reconnect after this


def test_many_health_requests_start_one_engine_for_the_version(monkeypatch, config):
    from app import main
    starts, gate = [], threading.Event()

    class Probe:
        name = "Probe 1"

        def __init__(self, *_):
            starts.append(1)

        def __enter__(self):
            gate.wait(2)
            if len(starts) == 1 and broken:
                raise EngineFailed("handshake")
            return self

        def __exit__(self, *_):
            pass
    monkeypatch.setattr(main, "Engine", Probe)
    monkeypatch.setattr(main, "fingerprint", lambda _: "same")
    for broken in (False, True):
        starts.clear()
        probe = main.engine_probe(config)
        answers = []
        threads = [threading.Thread(target=lambda: answers.append(probe())) for _ in range(8)]
        for thread in threads:
            thread.start()
        gate.set()
        for thread in threads:
            thread.join()
        gate.clear()
        assert len(starts) == 1 and len(answers) == 8
        assert probe() == answers[0] and len(starts) == 1  # a failure is not retried at once either


def test_a_game_deleted_while_its_review_is_asked_for_is_reported(client, imported):
    from app.db.models import Game
    from app.errors import AppError
    game = imported()
    with client.app.state.factory() as db:
        row = db.get(Game, game)
    client.delete(f"{API}/games/{game}")
    with pytest.raises(AppError) as error:
        client.app.state.jobs.submit(row, "quick", False)
    assert error.value.code == "GAME_NOT_FOUND"


def test_events_survive_requests_from_other_threads(client, scripted):
    """The worker and the requests both write events. Without one lock, a loop over them breaks while the other adds one."""
    jobs = client.app.state.jobs
    run = type("Run", (), dict(id="r0", game_id="g0"))()
    errors, stop = [], threading.Event()

    def worker():
        while not stop.is_set():
            try:
                jobs._emit(run, "progress", {})
                jobs.events("r0", 0)
            except RuntimeError as error:
                errors.append(error)
    threads = [threading.Thread(target=worker) for _ in range(2)]
    for thread in threads:
        thread.start()
    for n in range(20000):
        other = type("Run", (), dict(id=f"x{n % 60}", game_id="g"))()
        try:
            jobs._emit(other, "completed" if n % 2 else "queued", {})
        except RuntimeError as error:
            errors.append(error)
    stop.set()
    for thread in threads:
        thread.join()
    assert errors == []
