"""Milestone 3 on real data: a real Chess.com game reviewed by the real Stockfish, then every installed tool.

Main tools must give a real answer or a stated reason. Optional tools are reported as found or missing, never faked.
"""
import os
from pathlib import Path
import sys
import tempfile
import time

from server import Server

PLAYER = os.environ.get("CHESS_LAB_SMOKE_PLAYER", "erik")
REASONS = {"endgame": {"NO_ENDGAME"}, "time-management": {"NO_CLOCKS", "NO_TIME_CONTROL", "CORRESPONDENCE"}, "performance-rating": {"NO_CALIBRATED_MODEL"}}
passed = 0


def ok(value, text: str):
    global passed
    if not value:
        sys.exit(f"FAILED: {text}")
    passed += 1
    print("ok  ", text)


def wait(app: Server, run: dict, seconds=600) -> dict:
    end = time.time() + seconds
    while run["status"] in ("queued", "running") and time.time() < end:
        time.sleep(.2)
        run = app.call("GET", f"/tool-runs/{run['id']}")
    return run


with tempfile.TemporaryDirectory() as temp:
    app = Server(Path(temp) / "lab.sqlite")
    ok(not app.call("POST", "/players/import", dict(username=PLAYER))["offline"], f"{PLAYER} imported from Chess.com")
    for _ in range(24):
        page = app.call("GET", f"/players/{PLAYER}/games?limit=50")
        if len(page["items"]) >= 5 or not page["coverage"]["hasOlder"]:
            break
        app.call("POST", f"/players/{PLAYER}/sync", dict(older=1))
    details = [app.call("GET", f"/games/{g['id']}?player={PLAYER}") for g in page["items"][:20]]
    timed = [d for d in details if d["game"].get("timeClass") not in (None, "daily")]  # so time management has a running clock to read
    long = [d for d in timed or details if len(d["moves"]) >= 30] or [d for d in timed or details if len(d["moves"]) >= 16]
    ok(bool(long), f"a game with at least 16 half-moves among {len(details)}")
    detail = min(long, key=lambda d: len(d["moves"]))
    game, plies = detail["game"]["id"], len(detail["moves"])
    begin = time.time()
    _, review = app.review(game, "quick")
    ok(review["status"] == "completed", f"{plies} half-moves reviewed by {review['engine']['name']} in {time.time() - begin:.1f} s")
    ok(review["moves"][0]["positionBefore"].get("wdl") is not None, "the review carries Stockfish WDL")

    catalog = {t["id"]: t for t in app.call("GET", "/tools")["tools"]}
    main = [t for t in catalog.values() if t["priority"] == "P0"]
    ok(len(main) >= 15 and all(t["available"] for t in main), f"{len(main)} main tools installed and available")
    for tool in (t for t in main if "game" in t["scope"]):
        run = wait(app, app.call("POST", f"/tools/{tool['id']}/runs", dict(gameId=game)))
        answer = run["status"] in ("completed", "partial") or (run["status"] == "unavailable" and run["errorCode"] in REASONS.get(tool["id"], set()))
        ok(answer, f"{tool['id']}: {run['status']}{' ' + run['errorCode'] if run['errorCode'] else ''} in {run['seconds']} s")
        if run["status"] in ("completed", "partial"):  # "unavailable" is kept as a record but asked again next time
            again = app.call("POST", f"/tools/{tool['id']}/runs", dict(gameId=game))
            ok(again["id"] == run["id"] and again["cacheHit"], f"{tool['id']}: the stored result is reused")
    lines = app.call("POST", "/tools/candidate-lines/runs", dict(gameId=game, ply=10))
    played = detail["moves"][9]["san"]
    ok(lines["status"] == "completed" and lines["result"]["data"]["played"]["san"] == played and lines["result"]["data"]["lines"], f"move 10 ({played}) beside the engine's lines")
    tactics = app.call("GET", f"/games/{game}/tool-runs")["items"]
    ok(len(tactics) >= len([t for t in main if "game" in t["scope"]]), f"{len(tactics)} runs kept for the game")
    for tool, settings in (("performance-trends", {}), ("playing-style", dict(minGames=5, minReviewed=3)), ("time-use", dict(minGames=3))):
        run = app.call("POST", f"/tools/{tool}/runs", dict(player=PLAYER, settings=settings))
        data = (run["result"] or {}).get("data") or {}
        ok(run["status"] in ("completed", "partial", "unavailable") and (run["status"] != "unavailable" or run["errorCode"] == "TOO_FEW_GAMES"),
           f"{tool}: {run['status']} {run['errorCode'] or ''} over {data.get('games') if isinstance(data.get('games'), int) else len(data.get('games') or [])} games")
    for tool in (t for t in catalog.values() if t["priority"] == "P1"):
        print("info", f"{tool['id']}: {'installed' if tool['available'] else 'missing, ' + str(tool['reason'])}")
    app.stop()
    ok(not app.engines(), "no engine is left running")
print(f"{passed} live tool checks passed")
