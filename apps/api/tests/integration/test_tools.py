"""The registry of milestone 3 with stand-in tools. None of them is part of the app: they register like any new tool would."""
import dataclasses
import threading
import time

import chess.engine
from fastapi.testclient import TestClient
import httpx
import pytest

from app.main import create
from app.tools.base import Availability, Cancelled, Metric, ToolMetadata, ToolResult
from app.tools.registry import Registry
from tests.conftest import ORIGIN, provider_game
from tests.fixtures import golden

API = "/api/v1"


class Counter:
    """Counts the reviewed half-moves. Instant, needs a review."""
    metadata = ToolMetadata(id="counter", version="1", priority="P0", scope=("game", "move"), algorithm="count rows", settings=dict(side="both"))

    def __init__(self):
        self.calls = 0

    def availability(self, runtime):
        return Availability(available=True)

    def validate(self, settings):
        if settings["side"] not in ("both", "white", "black"):
            raise ValueError("side")

    def run(self, request, context):
        self.calls += 1
        rows = [r for r in context.review["rows"] if context.settings["side"] in ("both", r["side"])]
        if request.ply:
            rows = [r for r in rows if r["ply"] == request.ply]
        return ToolResult(status="completed", metrics=(Metric(name="rows", value=len(rows), unit="count"),), coverage=dict(analyzed=len(rows)))


class Double:
    metadata = ToolMetadata(id="double", version="1", priority="P0", scope=("game",), requires=("counter",), algorithm="twice the count")

    def availability(self, runtime):
        return Availability(available=True)

    def validate(self, settings):
        pass

    def run(self, request, context):
        count = context.results["counter"].metrics[0].value
        return ToolResult(status="completed", metrics=(Metric(name="twice", value=2 * count, unit="count"),))


class Slow:
    metadata = ToolMetadata(id="slow", version="1", priority="P1", scope=("game",), needs_review=False, algorithm="waits", cost="engine")

    def __init__(self):
        self.started = threading.Event()

    def availability(self, runtime):
        return Availability(available=True)

    def validate(self, settings):
        pass

    def run(self, request, context):
        self.started.set()
        while True:
            context.check()
            time.sleep(.01)


class Missing:
    metadata = ToolMetadata(id="missing", version="1", priority="P1", scope=("game",), needs_review=False, algorithm="needs an engine that is not here")

    def availability(self, runtime):
        return Availability(available=False, reason="LC0_NOT_INSTALLED", setup="docs/analysis/setup.md#lc0")

    def validate(self, settings):
        pass

    def run(self, request, context):
        raise AssertionError("never runs")


class AfterMissing(Double):
    metadata = ToolMetadata(id="after-missing", version="1", priority="P1", scope=("game",), requires=("missing",), algorithm="x")


class Broken(Double):
    metadata = ToolMetadata(id="broken", version="1", priority="P0", scope=("game",), algorithm="fails")

    def run(self, request, context):
        raise KeyError("bug")


class Games:
    metadata = ToolMetadata(id="games", version="1", priority="P0", scope=("player",), needs_review=False, algorithm="counts reviewed games")

    def availability(self, runtime):
        return Availability(available=True)

    def validate(self, settings):
        pass

    def run(self, request, context):
        return ToolResult(status="completed", metrics=(Metric(name="games", value=len(context.history), unit="count"),),
                          data=dict(colors=[g["color"] for g in context.history], tactics=[g["tactics"] for g in context.history]))


@pytest.fixture
def box():
    return dict(counter=Counter(), slow=Slow())


@pytest.fixture
def client(config, provider, scripted, box):
    tools = [box["counter"], Double(), box["slow"], Missing(), AfterMissing(), Broken(), Games()]
    with TestClient(create(dataclasses.replace(config, job_seconds=2), transport=httpx.MockTransport(provider), make_engine=lambda: scripted, tools=tools),
                    base_url=ORIGIN) as running:
        yield running


def run(client, tool, **body):
    return client.post(f"{API}/tools/{tool}/runs", json=body)


def reviewed(client, imported, pgn=golden.MATE):
    game = imported(pgn)
    begun = client.post(f"{API}/games/{game}/analyses", json={}).json()
    client.app.state.jobs.wait(begun["id"])
    return game, begun["id"]


def test_the_catalog_says_what_can_run(client):
    tools = {t["id"]: t for t in client.get(f"{API}/tools").json()["tools"]}
    assert set(tools) == {"counter", "double", "slow", "missing", "after-missing", "broken", "games"}
    assert tools["missing"]["available"] is False and tools["missing"]["reason"] == "LC0_NOT_INSTALLED" and tools["missing"]["setup"] == "docs/analysis/setup.md#lc0"
    assert tools["double"]["requires"] == ["counter"] and tools["slow"]["cost"] == "engine" and tools["counter"]["settings"] == dict(side="both")


def test_a_tool_needs_a_review_and_then_reuses_its_result(client, imported, box):
    game = imported()
    first = run(client, "counter", gameId=game)
    assert first.status_code == 200 and first.json()["status"] == "unavailable" and first.json()["errorCode"] == "NO_REVIEW"
    game, review = reviewed(client, imported)
    done = run(client, "counter", gameId=game).json()
    assert done["status"] == "completed" and done["reviewId"] == review and done["result"]["metrics"] == [dict(name="rows", value=7, unit="count")]
    again = run(client, "counter", gameId=game).json()
    assert again["id"] == done["id"] and again["cacheHit"] and box["counter"].calls == 1
    move = run(client, "counter", gameId=game, ply=3).json()
    assert move["result"]["metrics"][0]["value"] == 1 and move["id"] != done["id"]


def test_settings_and_versions_change_the_key(client, imported, box):
    game, _ = reviewed(client, imported)
    both = run(client, "counter", gameId=game).json()
    white = run(client, "counter", gameId=game, settings=dict(side="white")).json()
    assert white["id"] != both["id"] and white["result"]["metrics"][0]["value"] == 4 and white["settings"] == dict(side="white")
    assert run(client, "counter", gameId=game, settings=dict(depth=30)).json()["error"]["code"] == "TOOL_SETTINGS"
    refused = run(client, "counter", gameId=game, settings=dict(side="nobody"))
    assert refused.status_code == 422 and refused.json()["error"]["code"] == "TOOL_SETTINGS"  # refused before anything is stored
    registry = client.app.state.tools.registry
    key = registry.key("double", dict(game="x"), {})
    box["counter"].metadata = box["counter"].metadata.model_copy(update=dict(version="2"))
    assert registry.key("double", dict(game="x"), {}) != key  # a new version of a requirement, too


def test_requirements_run_first_and_are_kept(client, imported):
    game, _ = reviewed(client, imported)
    double = run(client, "double", gameId=game).json()
    assert double["result"]["metrics"] == [dict(name="twice", value=14, unit="count")]
    runs = client.get(f"{API}/games/{game}/tool-runs").json()["items"]
    assert sorted(r["toolId"] for r in runs) == ["counter", "double"]


def test_unavailable_tools_say_why_and_so_do_tools_that_need_them(client, imported):
    game = imported()
    assert run(client, "missing", gameId=game).json()["errorCode"] == "LC0_NOT_INSTALLED"
    assert run(client, "after-missing", gameId=game).json()["errorCode"] == "REQUIRES:missing"
    assert run(client, "nothing", gameId=game).json()["error"]["code"] == "TOOL_NOT_FOUND"


def test_a_slow_tool_waits_in_its_queue_and_can_be_cancelled(client, imported, box):
    game = imported()
    begun = run(client, "slow", gameId=game)
    assert begun.status_code == 202 and begun.json()["status"] in ("queued", "running")
    assert box["slow"].started.wait(5)
    stopped = client.post(f"{API}/tool-runs/{begun.json()['id']}/cancel").json()
    assert stopped["status"] == "cancelled"
    again = run(client, "slow", gameId=game).json()
    assert again["id"] != begun.json()["id"]  # a cancelled run is never reused
    for _ in range(100):
        if (now := client.get(f"{API}/tool-runs/{again['id']}").json())["status"] not in ("queued", "running"):
            break
        time.sleep(.05)
    assert now["status"] == "failed" and now["errorCode"] == "TIMEOUT"  # two seconds in this test


def test_a_failing_tool_is_reported_and_changes_nothing_else(client, imported):
    game, review = reviewed(client, imported)
    before = client.get(f"{API}/analyses/{review}").json()
    failed = run(client, "broken", gameId=game).json()
    assert failed["status"] == "failed" and failed["errorCode"] == "TOOL_FAILED"
    run(client, "double", gameId=game)
    assert client.get(f"{API}/analyses/{review}").json() == before  # tools never change the review


def test_selections_are_checked(client, imported):
    game, _ = reviewed(client, imported)
    assert run(client, "double", gameId=game, ply=1).json()["error"]["code"] == "TOOL_SCOPE"
    assert run(client, "counter", gameId=game, ply=99).json()["error"]["code"] == "PLY_OUT_OF_RANGE"
    assert run(client, "counter").json()["error"]["code"] == "TOOL_SELECTION"
    assert run(client, "counter", gameId=game, player="alpha").json()["error"]["code"] == "TOOL_SELECTION"
    assert run(client, "counter", gameId="nothing").json()["error"]["code"] == "GAME_NOT_FOUND"


def test_player_tools_see_the_reviewed_games(client, provider):
    provider.add("2026-01", provider_game(1), provider_game(2, golden.MATE, results=("win", "checkmated")))
    client.post(f"{API}/players/import", json=dict(username="alpha"))
    first = run(client, "games", player="alpha").json()
    assert first["result"]["metrics"][0]["value"] == 0
    game = client.get(f"{API}/players/alpha/games").json()["items"][0]["id"]
    client.app.state.jobs.wait(client.post(f"{API}/games/{game}/analyses", json={}).json()["id"])
    second = run(client, "games", player="alpha").json()
    assert second["id"] != first["id"] and second["result"]["metrics"][0]["value"] == 1  # a new review is a new input


def test_deleting_a_game_removes_its_tool_runs(client, imported):
    game, _ = reviewed(client, imported)
    run(client, "double", gameId=game)
    client.delete(f"{API}/games/{game}")
    assert client.get(f"{API}/games/{game}/tool-runs").json()["error"]["code"] == "GAME_NOT_FOUND"
    with client.app.state.factory() as db:
        from app.db.models import ToolRun
        assert db.query(ToolRun).count() == 0


def test_the_registry_refuses_cycles_unknown_requirements_and_twins():
    class A(Double):
        metadata = ToolMetadata(id="first", version="1", priority="P0", scope=("game",), requires=("second",), algorithm="x")

    class B(Double):
        metadata = ToolMetadata(id="second", version="1", priority="P0", scope=("game",), requires=("first",), algorithm="x")
    with pytest.raises(ValueError, match="circle"):
        Registry([A(), B()])
    with pytest.raises(ValueError, match="not installed"):
        Registry([A()])
    with pytest.raises(ValueError, match="Two tools"):
        Registry([Counter(), Counter()])
    assert Registry([Counter(), Double()]).order("double") == ["counter", "double"]


def test_the_review_tools_are_installed_and_say_when_wdl_is_missing(config, provider, scripted, imported_factory=None):
    """The scripted engine of these tests reports no WDL, so expected points are unavailable and the others work."""
    with TestClient(create(config, transport=httpx.MockTransport(provider), make_engine=lambda: scripted), base_url=ORIGIN) as client:
        ids = [t["id"] for t in client.get(f"{API}/tools").json()["tools"]][:6]
        assert ids == ["centipawn-loss", "win-chance", "accuracy", "candidate-lines", "critical-moments", "expected-points"]
        game = client.post(f"{API}/games/import-pgn", json=dict(pgn=golden.MATE)).json()["id"]
        client.app.state.jobs.wait(client.post(f"{API}/games/{game}/analyses", json={}).json()["id"])
        found = {tool: run(client, tool, gameId=game).json() for tool in ids}
        assert {tool: r["status"] for tool, r in found.items()} == dict.fromkeys(ids[:-1], "completed") | {"expected-points": "unavailable"}
        assert found["expected-points"]["errorCode"] == "NO_WDL"
        board = {tool: run(client, tool, gameId=game).json()["status"] for tool in ("positional", "opening", "phase", "endgame")}
        assert board == dict(positional="completed", opening="completed", phase="completed", endgame="unavailable")  # a mate in four reaches no endgame
        assert run(client, "time-management", gameId=game).json()["errorCode"] == "NO_TIME_CONTROL"
        found = run(client, "tactics", gameId=game).json()
        assert found["status"] == "completed" and any(e["mate"] for e in found["result"]["data"]["events"])  # the scripted game ends in mate
        timed = client.post(f"{API}/games/import-pgn", json=dict(pgn=golden.RESIGNED.replace('[Event', '[TimeControl "180"]\n[Event'))).json()["id"]
        clock = run(client, "time-management", gameId=timed).json()
        assert clock["status"] == "partial" and clock["result"]["coverage"] == dict(moves=6, withClock=3)  # only three moves carry a clock
        assert clock["result"]["data"]["moves"][0]["think"] == 0.0 and clock["result"]["data"]["moves"][1]["think"] == 1.5


def test_one_new_tool_joins_the_installed_ones_without_changing_them(config, provider, scripted):
    """A plug-in is one class handed to the registry. The installed tools and their answers stay as they were."""
    from app.tools import default_tools
    installed = default_tools()
    with TestClient(create(config, transport=httpx.MockTransport(provider), make_engine=lambda: scripted, tools=[*installed, Counter()]), base_url=ORIGIN) as client:
        ids = [t["id"] for t in client.get(f"{API}/tools").json()["tools"]]
        assert ids == [t.metadata.id for t in installed] + ["counter"]
        game = client.post(f"{API}/games/import-pgn", json=dict(pgn=golden.MATE)).json()["id"]
        client.app.state.jobs.wait(client.post(f"{API}/games/{game}/analyses", json={}).json()["id"])
        assert run(client, "counter", gameId=game).json()["result"]["metrics"][0]["value"] == 7
        assert run(client, "critical-moments", gameId=game).json()["status"] == "completed"


def done(client, reply) -> dict:
    found = reply.json()
    for _ in range(200):
        if found["status"] not in ("queued", "running"):
            return found
        time.sleep(.05)
        found = client.get(f"{API}/tool-runs/{found['id']}").json()
    raise AssertionError("the tool did not finish")


def test_a_deep_review_really_searches_deeper_and_wider(config, provider, scripted):
    with TestClient(create(config, transport=httpx.MockTransport(provider), make_engine=lambda: scripted), base_url=ORIGIN) as client:
        game = client.post(f"{API}/games/import-pgn", json=dict(pgn=golden.MATE)).json()["id"]
        begun = client.post(f"{API}/games/{game}/analyses", json=dict(preset="deep")).json()
        client.app.state.jobs.wait(begun["id"])
        review = client.get(f"{API}/analyses/{begun['id']}").json()
        assert review["status"] == "completed" and review["preset"] == "deep"
        wide = {(c[1].depth, c[1].seconds, c[2]) for c in scripted.calls if c[3] is None}
        assert (24, 30.0, 5) in wide and wide <= {(24, 30.0, 5), (28, 90.0, 5)}  # the second is the review's usual closer look at a doubtful move


def test_the_deep_check_searches_the_critical_moments_again_and_changes_no_review(config, provider, scripted):
    from app.analysis.engine import Budget
    with TestClient(create(config, transport=httpx.MockTransport(provider), make_engine=lambda: scripted), base_url=ORIGIN) as client:
        card = next(t for t in client.get(f"{API}/tools").json()["tools"] if t["id"] == "deep-check")
        assert (card["priority"], card["cost"], card["needsEngine"], card["available"]) == ("P0", "engine", True, True)
        game = client.post(f"{API}/games/import-pgn", json=dict(pgn=golden.MATE)).json()["id"]
        begun = client.post(f"{API}/games/{game}/analyses", json={}).json()
        client.app.state.jobs.wait(begun["id"])
        stored = client.get(f"{API}/analyses/{begun['id']}").json()
        moments = run(client, "critical-moments", gameId=game).json()["result"]["data"]["moments"]
        assert moments
        scripted.calls.clear()
        found = done(client, run(client, "deep-check", gameId=game, settings=dict(limit=2, depth=26, seconds=5)))
        assert found["status"] == "completed", found
        checked = found["result"]["data"]["moments"]
        assert [m["ply"] for m in checked] == [m["ply"] for m in moments[:2]]
        assert all(m["deep"]["depth"] == 26 and m["stored"]["depth"] == 8 and m["deep"]["pv"] for m in checked)
        assert {c[1] for c in scripted.calls} == {Budget(26, 5.0)} and {c[2] for c in scripted.calls} <= {1, 5}
        assert all(m["deep"]["drop"] is not None for m in checked)
        assert client.get(f"{API}/analyses/{begun['id']}").json() == stored  # the review is not changed
        assert scripted.open == 0  # the borrowed engine was closed
        refused = run(client, "deep-check", gameId=game, settings=dict(depth=40))
        assert (refused.status_code, refused.json()["error"]["code"]) == (422, "TOOL_SETTINGS")
        bare = client.post(f"{API}/games/import-pgn", json=dict(pgn=golden.CASTLING)).json()["id"]
        assert done(client, run(client, "deep-check", gameId=bare))["errorCode"] == "NO_REVIEW"


def test_the_resource_panel_says_what_this_mac_gives_the_analysis(client):
    found = client.get(f"{API}/resources").json()
    assert found["engine"]["available"] and {p["name"]: (p["depth"], p["multipv"]) for p in found["presets"]} == dict(quick=(13, 2), standard=(18, 3), deep=(24, 5))
    assert {x["name"]: x["env"] for x in found["settings"]} == dict(threads="CHESS_LAB_THREADS", hash="CHESS_LAB_HASH_MB", jobSeconds="CHESS_LAB_JOB_SECONDS",
                                                                   queue="CHESS_LAB_QUEUE", maxPlies="CHESS_LAB_MAX_PLIES")
    assert next(x for x in found["settings"] if x["name"] == "jobSeconds")["value"] == 2  # this test's limit
    assert set(found["jobs"]) == {"reviewsQueued", "reviewsRunning", "toolsQueued", "toolsRunning"}
    assert found["storage"]["databaseBytes"] > 0 and found["storage"]["games"] == 0
    assert [x["name"] for x in found["optional"]] == ["lc0", "lc0Weights", "maia", "syzygy", "calibration"]  # installed or not, on this Mac
    assert next(x for x in found["optional"] if x["name"] == "calibration")["installed"] is False  # no model in a test


class Waits(Slow):
    """An engine tool with a setting, so that each value is a run of its own."""
    metadata = ToolMetadata(id="waits", version="1", priority="P1", scope=("game",), needs_review=False, algorithm="waits", cost="engine", settings=dict(n=0))


class Crash(Double):
    """Like LCZero that dies while it starts."""
    metadata = ToolMetadata(id="crash", version="1", priority="P1", scope=("game",), needs_review=False, algorithm="dies")
    error = chess.engine.EngineTerminatedError("engine process died unexpectedly")

    def run(self, request, context):
        raise self.error


class QueuedCrash(Crash):
    metadata = ToolMetadata(id="queued-crash", version="1", priority="P1", scope=("game",), needs_review=False, algorithm="dies", cost="engine")
    error = RuntimeError("an unexpected bug")


class Echo(Double):
    metadata = ToolMetadata(id="echo", version="1", priority="P0", scope=("game",), needs_review=False, algorithm="names its game")

    def run(self, request, context):
        return ToolResult(status="completed", data=dict(game=context.game["id"]))


@pytest.fixture
def lone(config, provider, scripted):
    tools = [Waits(), Crash(), QueuedCrash(), Echo()]
    with TestClient(create(dataclasses.replace(config, job_seconds=5, queue=2), transport=httpx.MockTransport(provider), make_engine=lambda: scripted, tools=tools),
                    base_url=ORIGIN) as running:
        yield running


def finished(client, reply) -> dict:
    for _ in range(200):
        if (now := client.get(f"{API}/tool-runs/{reply['id']}").json())["status"] not in ("queued", "running"):
            return now
        time.sleep(.05)
    return now


def test_the_engine_tool_queue_admits_only_its_capacity(lone, imported):
    game = imported()
    replies = [run(lone, "waits", gameId=game, settings=dict(n=n)) for n in range(4)]
    assert [r.status_code for r in replies[:3]] == [202, 202, 202]  # one running, two waiting
    assert replies[3].status_code == 429 and replies[3].json()["error"]["code"] == "QUEUE_FULL"
    for reply in replies[:3]:
        lone.post(f"{API}/tool-runs/{reply.json()['id']}/cancel")


def test_a_tool_whose_engine_dies_is_finished_not_left_running(lone, imported):
    game = imported()
    died = run(lone, "crash", gameId=game).json()
    assert (died["status"], died["errorCode"]) == ("failed", "ENGINE_FAILED")
    queued = finished(lone, run(lone, "queued-crash", gameId=game).json())
    assert (queued["status"], queued["errorCode"]) == ("failed", "TOOL_FAILED")
    again = run(lone, "queued-crash", gameId=game).json()
    assert again["id"] != queued["id"]  # a failed run is never reused


def test_two_games_with_the_same_moves_keep_their_own_results(lone, imported):
    from sqlalchemy.orm import make_transient
    from app.db.models import Game
    game = imported()
    with lone.app.state.factory.begin() as db:
        twin = db.get(Game, game)
        db.expunge(twin)
        make_transient(twin)
        twin.id, twin.source_game_key = "twin-game", "twin-game"
        db.add(twin)
    first = run(lone, "echo", gameId=game).json()
    second = run(lone, "echo", gameId="twin-game").json()
    assert second["id"] != first["id"] and second["result"]["data"]["game"] == "twin-game"


def test_a_tactics_run_of_one_move_does_not_replace_the_whole_game_in_history(client, provider):
    from app.db.models import AnalysisRun, ToolRun
    provider.add("2026-01", provider_game(1))
    client.post(f"{API}/players/import", json=dict(username="alpha"))
    game = client.get(f"{API}/players/alpha/games").json()["items"][0]["id"]
    review = client.post(f"{API}/games/{game}/analyses", json={}).json()["id"]
    client.app.state.jobs.wait(review)
    with client.app.state.factory.begin() as db:
        for n, ply in enumerate((None, 3)):  # the whole game first, then one move
            db.add(ToolRun(id=f"t{n}", tool_id="tactics", tool_version="2", game_id=game, player_id=None, review_id=review, ply=ply, settings_json={},
                           cache_key=f"k{n}", status="completed", result_json=dict(status="completed", data=dict(scope="game" if ply is None else "move")),
                           error_code=None, created_at=1000 + n, finished_at=1000 + n, seconds=0.1))
    found = run(client, "games", player="alpha").json()
    assert found["result"]["data"]["tactics"] == [dict(scope="game")]
