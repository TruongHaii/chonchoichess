"""Lichess players next to Chess.com ones: the same list, calendar, filters and deletion, from another site."""
import calendar
import json

from fastapi.testclient import TestClient
import httpx
import pytest

from app.main import create
from app.services import lichess
from tests.conftest import ORIGIN, ChessCom, provider_game
from tests.fixtures import golden

API = "/api/v1"
NOW = calendar.timegm((2026, 12, 11, 12, 0, 0))
JOINED = calendar.timegm((2026, 10, 3, 0, 0, 0))


def utc(*parts) -> int:
    return calendar.timegm((*parts, 0, 0, 0, 0)[:6])


def lichess_game(number: int, pgn: str = golden.RESIGNED, white="Gamma", black="Delta", winner="black", status="resign", created=utc(2026, 11, 5), ends=600, **changes) -> dict:
    user = lambda name: dict(user=dict(name=name, id=name.casefold()), rating=1600 + number) if name else dict(aiLevel=3)
    item = dict(id=f"Game{number:04}", rated=True, variant="standard", speed="blitz", perf="blitz", createdAt=created * 1000, lastMoveAt=(created + ends) * 1000,
                status=status, players=dict(white=user(white), black=user(black)), pgn=pgn, clock=dict(initial=180, increment=2, totalTime=260))
    if winner:
        item["winner"] = winner
    return item | changes


class Lichess:
    """Answers like lichess.org: one profile, and finished games filtered by the moment they were created."""

    def __init__(self):
        self.games, self.requests, self.script = [], [], []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if self.script and (answer := self.script.pop(0)):
            return answer
        if request.url.path == "/api/user/gamma":
            return httpx.Response(200, json=dict(id="gamma", username="Gamma", createdAt=JOINED * 1000, title="FM", profile=dict(bio="private")))
        if request.url.path == "/api/games/user/gamma":
            since, until = int(request.url.params["since"]), int(request.url.params["until"])
            found = sorted((g for g in self.games if since <= g.get("createdAt", since) <= until), key=lambda g: -g.get("createdAt", since))
            return httpx.Response(200, text="".join(json.dumps(g) + "\n" for g in found), headers={"Content-Type": "application/x-ndjson"})
        return httpx.Response(404, json=dict(error="Not found"))


@pytest.fixture
def site():
    return Lichess()


@pytest.fixture
def client(config, site, scripted, waits, monkeypatch):
    monkeypatch.setattr("app.services.games.now", lambda: NOW)
    chesscom = ChessCom()
    chesscom.add("2026-11", provider_game(1, white="Gamma", black="Beta"))
    chesscom.name = "gamma"
    both = lambda request: site(request) if request.url.host == "lichess.org" else chesscom(request)
    with TestClient(create(config, transport=httpx.MockTransport(both), make_engine=lambda: scripted, sleep=waits.append), base_url=ORIGIN) as running:
        yield running


def add(client, name="Gamma", provider="lichess"):
    return client.post(f"{API}/players/import", json=dict(username=name, provider=provider))


def cards(client, query=""):
    return client.get(f"{API}/players/lichess:gamma/games{query}").json()


def test_a_lichess_player_shows_the_players_own_results(client, site):
    site.games += [lichess_game(1), lichess_game(2, golden.MATE, winner="white", status="mate", created=utc(2026, 12, 1)),
                   lichess_game(3, golden.CASTLING, "Delta", "gamma", winner=None, status="draw", created=utc(2026, 11, 20)),
                   lichess_game(4, golden.TIMEOUT, "Gamma", None, winner="white", status="outoftime", created=utc(2026, 10, 9), speed="classical")]
    reply = add(client).json()
    assert reply["player"] | dict(fetchedAt=None) == dict(username="lichess:gamma", provider="lichess", displayName="Gamma", name=None, title="FM",
                                                           url="https://lichess.org/@/gamma", fetchedAt=None)
    assert reply["coverage"]["monthsAvailable"] == 3 and reply["coverage"]["gamesStored"] == 4
    found = cards(client)["items"]
    assert [(g["outcome"], g["playerColor"], g["termination"], g["timeClass"], g["source"]) for g in found] == [
        ("win", "white", "checkmated", "blitz", "lichess"), ("draw", "black", "agreed", "blitz", "lichess"),
        ("loss", "white", "resigned", "blitz", "lichess"), ("win", "white", "timeout", "rapid", "lichess")]
    assert found[0]["url"] == "https://lichess.org/Game0002" and found[0]["timeControl"] == "180+2" and found[0]["white"]["rating"] == 1602
    assert found[-1]["black"]["name"] == "Stockfish level 3"
    assert {r.url.host for r in site.requests} == {"lichess.org"} and all("authorization" not in r.headers for r in site.requests)
    month = [r for r in site.requests if "since" in r.url.params][0]
    assert month.headers["accept"] == "application/x-ndjson" and month.url.params["evals"] == "false"
    assert int(month.url.params["since"]) == utc(2026, 12, 1) * 1000 and int(month.url.params["until"]) == utc(2027, 1, 1) * 1000 - 1


def test_only_completed_standard_games_are_kept(client, site):
    site.games += [lichess_game(1), lichess_game(2, variant="chess960"), lichess_game(3, status="aborted", winner=None),
                   lichess_game(4, golden.RESIGNED.replace("0-1", "*"), status="started", winner=None), lichess_game(5, winner="white"),
                   lichess_game(6, white="Epsilon"), dict(id="bad", createdAt=utc(2026, 11, 5) * 1000), lichess_game(8, golden.REFUSED["illegal move"][0])]
    assert add(client).json()["coverage"]["skipped"] == dict(variant=1, unfinished=2, invalid=4)
    assert len(cards(client)["items"]) == 1


def test_the_same_name_on_both_sites_stays_two_players(client, site):
    site.games.append(lichess_game(1))
    assert add(client).json()["player"]["username"] == "lichess:gamma"
    assert add(client, "gamma", "chesscom").json()["player"] == add(client, "gamma", "chesscom").json()["player"]
    chess = client.get(f"{API}/players/gamma/games").json()["items"]
    assert [g["source"] for g in chess] == ["chesscom"] and [g["source"] for g in cards(client)["items"]] == ["lichess"]
    assert client.delete(f"{API}/players/lichess:gamma").json()["deleted"] == 1
    assert client.get(f"{API}/players/lichess:gamma/games").status_code == 404
    assert len(client.get(f"{API}/players/gamma/games").json()["items"]) == 1


def test_a_game_that_began_the_day_before_is_found_for_its_day(client, site):
    """Lichess files games by their start. A game from 23:55 on 30 November that ended on 1 December belongs to 1 December."""
    site.games += [lichess_game(1, created=utc(2026, 11, 30, 23, 55)), lichess_game(2, created=utc(2026, 12, 3))]
    site.games += [lichess_game(10 + n, created=utc(2026, 12, 9, n % 20)) for n in range(30)]  # enough for a first page, so November waits
    add(client)
    day = dict(tz="UTC")
    december = client.get(f"{API}/players/lichess:gamma/calendar", params=dict(month="2026-12", **day)).json()
    assert december["days"][0] == dict(date="2026-12-01", count=0, known=False, future=False)  # November is not loaded yet
    assert client.post(f"{API}/players/lichess:gamma/cover", json={"from": "2026-12-01", "to": "2026-12-01", **day}).json() == dict(loaded=1, remaining=0)
    december = client.get(f"{API}/players/lichess:gamma/calendar", params=dict(month="2026-12", **day)).json()
    assert december["days"][0] == dict(date="2026-12-01", count=1, known=True, future=False)
    assert december["days"][2]["count"] == 1


@pytest.mark.parametrize("answer, code, status", [(httpx.Response(404), "PLAYER_NOT_FOUND", 404), (httpx.Response(429), "RATE_LIMITED", 429),
                                                  (httpx.Response(503), "PROVIDER_ERROR", 502), (httpx.Response(200, text="<html>"), "PROVIDER_ERROR", 502)])
def test_failures_of_lichess_are_explained(client, site, answer, code, status, waits):
    site.script = [answer] * 3
    reply = add(client)
    assert (reply.status_code, reply.json()["error"]["code"]) == (status, code)
    if code == "RATE_LIMITED":
        assert reply.json()["error"]["details"]["retryAfter"] == 60 and len(site.requests) == 1 and waits == []
        assert add(client).json()["error"]["code"] == "RATE_LIMITED" and len(site.requests) == 1  # a whole minute without asking


@pytest.mark.parametrize("name", ["a", "x" * 31, "-dash", "two words", "lichess:", "évite"])
def test_lichess_names_are_checked(client, name):
    assert add(client, name).json()["error"]["code"] == "INVALID_USERNAME"


def test_month_bounds_cover_the_whole_utc_month():
    assert lichess.bounds("2026-12") == (utc(2026, 12, 1) * 1000, utc(2027, 1, 1) * 1000)
    assert lichess.bounds("2024-02") == (utc(2024, 2, 1) * 1000, utc(2024, 3, 1) * 1000)
