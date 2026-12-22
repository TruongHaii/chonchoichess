"""Milestone 5: the public copy as its own process, with real Chess.com games and the real Stockfish, used by two
visitors who arrive under the public name as they would through the Cloudflare tunnel. The tunnel itself is checked
by hand through the real domain (docs/public-site.md)."""
import json
from pathlib import Path
import sys
import tempfile
import time
import urllib.error
import urllib.request

from server import Server

SITE = "chonchoichess.com"
PLAYER = "erik"
passed = 0


def ok(value, text: str):
    global passed
    if not value:
        sys.exit(f"FAILED: {text}")
    passed += 1
    print("ok  ", text)


class Visitor:
    """A browser: the public name, its own cookie, and same-origin requests."""

    def __init__(self, app: Server, host: str = SITE):
        self.app, self.host, self.cookie, self.headers = app, host, None, {}

    def call(self, method: str, path: str, body: dict | None = None):
        headers = {"Host": self.host, "Content-Type": "application/json", "Origin": f"https://{SITE}"}
        if self.cookie:
            headers["Cookie"] = self.cookie
        request = urllib.request.Request(f"http://127.0.0.1:{self.app.port}/api/v1{path}", method=method,
                                         data=None if body is None else json.dumps(body).encode(), headers=headers)
        try:
            reply = urllib.request.urlopen(request, timeout=180)
        except urllib.error.HTTPError as error:
            reply = error
        with reply:
            self.headers = reply.headers  # any case
            if given := reply.headers.get("Set-Cookie"):
                self.cookie = given.split(";", 1)[0]
            return json.load(reply)

    def review(self, game: str, preset: str = "quick", seconds: int = 1800) -> dict:
        started = self.call("POST", f"/games/{game}/analyses", dict(preset=preset))
        for _ in range(seconds * 5):
            run = self.call("GET", f"/analyses/{started['id']}")
            if run["status"] not in ("queued", "running"):
                return run
            time.sleep(.2)
        sys.exit("FAILED: the review did not finish")


with tempfile.TemporaryDirectory() as temp:
    app = Server(Path(temp) / "public.sqlite", CHESS_LAB_PUBLIC="1", CHESS_LAB_PUBLIC_ORIGIN=f"https://{SITE}", CHESS_LAB_COACH_MODEL="")
    first, second = Visitor(app), Visitor(app)
    health = first.call("GET", "/health")
    ok(health["mode"] == "public" and health["engine"]["available"], f"the public copy runs with {health['engine']['version']}")
    cookie = first.headers.get("Set-Cookie", "")
    ok("HttpOnly" in cookie and "Secure" in cookie and "max-age=31536000" in first.headers.get("Strict-Transport-Security", ""),
       "each browser gets a private, HTTPS-only cookie, and the site asks for HTTPS")
    ok(Visitor(app, "evil.example").call("GET", "/health")["error"]["code"] == "FORBIDDEN_HOST", "another name is refused")
    refused = [first.call(m, p)["error"]["code"] for m, p in (("GET", "/resources"), ("GET", "/export"), ("GET", "/coach"), ("DELETE", f"/players/{PLAYER}"))]
    ok(set(refused) == {"NOT_ON_PUBLIC_SITE"}, "the owner's pages, the full export, the AI guide and deleting a player do not exist")

    begin = time.time()
    ok(first.call("POST", "/players/import", dict(username=PLAYER)).get("player"), f"a visitor imported the real player {PLAYER} in {time.time() - begin:.1f} s")
    for _ in range(24):
        page = first.call("GET", f"/players/{PLAYER}/games?limit=50")
        if len(page["items"]) >= 3 or not page["coverage"]["hasOlder"]:
            break
        first.call("POST", f"/players/{PLAYER}/sync", dict(older=1))
    games = [g["id"] for g in page["items"]][:3]
    ok(len(games) == 3, "three real games to review")

    begin = time.time()
    run = first.review(games[0])
    ok(run["status"] == "completed" and run["moves"], f"a quick review by the real Stockfish in {time.time() - begin:.1f} s")
    again = second.call("POST", f"/games/{games[0]}/analyses", dict(preset="quick"))
    ok(again["id"] == run["id"] and again["cacheHit"], "another visitor gets the same review at once")
    ok(second.call("POST", f"/games/{games[0]}/analyses", dict(preset="deep"))["error"]["code"] == "NOT_ON_PUBLIC_SITE", "deep reviews are not offered")

    long = first.call("POST", f"/games/{games[1]}/analyses", dict(preset="standard"))
    busy = first.call("POST", f"/games/{games[2]}/analyses", dict(preset="quick"))
    ok(busy["error"]["code"] == "REVIEW_ACTIVE", "one review at a time for each visitor")
    ok(second.call("POST", f"/analyses/{long['id']}/cancel")["error"]["code"] == "NOT_YOURS", "nobody else can cancel it")
    first.call("POST", f"/analyses/{long['id']}/cancel")  # a running review stops at its next move
    for _ in range(300):
        if (state := first.call("GET", f"/analyses/{long['id']}")["status"]) not in ("queued", "running"):
            break
        time.sleep(.1)
    ok(state in ("cancelled", "completed"), f"its own visitor can ({state})")

    pgn = '[Event "Live"]\n[Result "1-0"]\n\n1. e4 e5 2. Qh5 Nc6 3. Bc4 Nf6 4. Qxf7# 1-0\n'
    mine = first.call("POST", "/games/import-pgn", dict(pgn=pgn))
    ok(mine.get("id") and [g["id"] for g in first.call("GET", "/games/imported")["items"]] == [mine["id"]], "a visitor's PGN game is in their own list")
    ok(second.call("GET", "/games/imported")["items"] == [], "and not in anybody else's")
    saved = first.call("POST", "/saved-moves", dict(gameId=games[0], ply=1, note="live"))
    ok(second.call("DELETE", f"/saved-moves/{saved['id']}")["error"]["code"] == "SAVED_MOVE_NOT_FOUND", "nobody else can delete a visitor's bookmark")

    app.stop()
    for _ in range(50):
        if not app.engines():
            break
        time.sleep(.1)
    ok(not app.engines(), "no engine is left after the public copy stops")

print(f"\n{passed} checks passed")
