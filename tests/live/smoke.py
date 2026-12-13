"""Real Chess.com, real Stockfish, real processes: import, review, cache, interrupt, restart, no orphans."""
import os
from pathlib import Path
import signal
import sys
import tempfile
import time

from server import Server

PLAYER = os.environ.get("CHESS_LAB_SMOKE_PLAYER", "erik")  # a founder of Chess.com, with a public profile
passed = 0


def ok(value, text: str):
    global passed
    if not value:
        sys.exit(f"FAILED: {text}")
    passed += 1
    print("ok  ", text)


def working(app: Server) -> list[int]:
    for _ in range(400):
        if found := app.engines():
            return found
        time.sleep(.05)
    sys.exit("FAILED: no engine started")


def gone(app: Server) -> bool:
    for _ in range(50):
        if not app.engines():
            return True
        time.sleep(.1)
    return False


def same(run: dict, other: dict) -> bool:
    return {**run, "lastSeq": 0} == {**other, "lastSeq": 0}  # it counts live events, which end with the app


with tempfile.TemporaryDirectory() as temp:
    database = Path(temp) / "lab.sqlite"
    app = Server(database)
    health = app.call("GET", "/health")
    ok(health["engine"]["available"], f"engine: {health['engine']['version']}")
    begin = time.time()
    found = app.call("POST", "/players/import", dict(username=PLAYER))
    ok(found.get("player", {}).get("username") == PLAYER and not found["offline"], f"a public profile was imported in {time.time() - begin:.1f} s")
    ok(app.call("POST", "/players/import", dict(username="zz-nobody-9x8y7z6"))["error"]["code"] == "PLAYER_NOT_FOUND", "an unknown player is reported")
    for _ in range(24):  # months
        page = app.call("GET", f"/players/{PLAYER}/games?limit=50")
        if page["items"] or not page["coverage"]["hasOlder"]:
            break
        app.call("POST", f"/players/{PLAYER}/sync", dict(older=1))
    days = dict(tz="Asia/Ho_Chi_Minh")
    oldest = app.call("GET", f"/players/{PLAYER}/calendar?month=2026-01&tz={days['tz']}")["oldestMonth"]
    month = lambda: app.call("GET", f"/players/{PLAYER}/calendar?month={oldest}&tz={days['tz']}")
    last = month()["days"][-1]["date"]
    period = {"from": f"{oldest}-01", "to": last, **days}
    before = month()
    begin = time.time()
    covered = app.call("POST", f"/players/{PLAYER}/cover", period)
    after, found = month(), app.call("GET", f"/players/{PLAYER}/games?limit=100&from={period['from']}&to={last}&tz={days['tz']}")
    ok(not before["coverage"]["complete"] and covered.get("loaded") and after["coverage"]["complete"], f"the first month of {PLAYER}, {oldest}, was downloaded for the calendar in {time.time() - begin:.1f} s")
    ok(found["totals"]["total"] == sum(day["count"] for day in after["days"]) > 0, f"calendar and list agree on {found['totals']['total']} games in that month")
    begin = time.time()
    lichess = app.call("POST", "/players/import", dict(username="thibault", provider="lichess"))
    ok(lichess["player"]["username"] == "lichess:thibault" and lichess["coverage"]["monthsAvailable"] > 100, f"the Lichess player thibault was imported in {time.time() - begin:.1f} s")
    december = {"from": "2024-12-01", "to": "2024-12-31", "tz": "UTC"}
    app.call("POST", "/players/lichess:thibault/cover", december)
    shown = app.call("GET", "/players/lichess:thibault/calendar?month=2024-12&tz=UTC")
    listed = app.call("GET", "/players/lichess:thibault/games?limit=100&from=2024-12-01&to=2024-12-31&tz=UTC")
    ok(shown["coverage"]["complete"] and listed["totals"]["total"] == sum(day["count"] for day in shown["days"]) > 0
       and {g["source"] for g in listed["items"]} == {"lichess"}, f"calendar and list agree on {listed['totals']['total']} Lichess games in December 2024")
    details = [app.call("GET", f"/games/{game['id']}?player={PLAYER}") for game in page["items"][:25]]
    long = [d for d in details if len(d["moves"]) >= 20]
    ok(bool(long), f"{PLAYER} has a game with at least 20 half-moves")
    detail = min(long, key=lambda d: len(d["moves"]))
    game, plies = detail["game"]["id"], len(detail["moves"])
    ok(game in {g["id"] for g in page["items"]} and detail["game"].get("plyCount") == plies,
       f"{len(page['items'])} completed games listed, one with {plies} half-moves opened")

    begin = time.time()
    first, run = app.review(game, "quick")
    ok(run["status"] == "completed" and len(run["moves"]) == plies, f"{plies} half-moves reviewed in {time.time() - begin:.1f} s")
    positions = [run["moves"][0]["positionBefore"], *(m["positionAfter"] for m in run["moves"])]
    ok(len(positions) == plies + 1 and all(p["kind"] != "unavailable" for p in positions), f"{plies + 1} positions have an evaluation")
    sides = [run["summary"][side] for side in ("white", "black")]
    ok([sum(s["counts"].values()) + s["pending"] for s in sides] == [(plies + 1) // 2, plies // 2], "the grades of both sides add up")
    ok(all(0 <= s["accuracy"] <= 100 for s in sides), "both accuracies are between 0 and 100")
    again = app.call("POST", f"/games/{game}/analyses", dict(preset="quick"))
    ok(again["cacheHit"] and again["id"] == first["id"], "a second request uses the stored review")

    started = app.call("POST", f"/games/{game}/analyses", dict(preset="standard"))
    working(app)
    time.sleep(1)
    seconds = app.stop()
    ok(gone(app), f"stopped during a review in {seconds:.1f} s, no Stockfish left")

    app = Server(database)
    ok(same(app.call("GET", f"/analyses/{first['id']}"), run), "after a restart the stored review is the same")
    stopped = app.call("GET", f"/analyses/{started['id']}")
    ok(stopped["status"] in ("failed", "cancelled"), f"the interrupted review is marked: {stopped['status']} {stopped['errorCode'] or ''}")
    app.call("POST", f"/games/{game}/analyses", dict(preset="standard"))
    working(app)
    app.stop(signal.SIGKILL)
    ok(gone(app), "even a killed app leaves no Stockfish behind")
    app = Server(database)
    ok(same(app.call("GET", f"/analyses/{first['id']}"), run), "the stored review survives a killed app")
    app.stop()
print(f"{passed} live checks passed")
