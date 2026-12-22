import calendar
import threading

import httpx
import pytest
from sqlalchemy import text

from app.db.models import Move
from app.services import chesscom, games
from tests.conftest import provider_game
from tests.fixtures import golden

API = "/api/v1"


def add(client, name="alpha"):
    return client.post(f"{API}/players/import", json=dict(username=name))


def cards(client, query="", name="alpha"):
    return client.get(f"{API}/players/{name}/games{query}").json()


def test_first_import_shows_newest_games_with_the_players_own_result(client, provider):
    provider.add("2026-01", provider_game(1), provider_game(2, golden.MATE, results=("win", "checkmated")), provider_game(3, golden.CASTLING, "Beta", "Alpha", ("agreed", "agreed")),
                 provider_game(4, golden.TIMEOUT, "Beta", "ALPHA", ("win", "timeout")))
    reply = add(client, "  ALPHA ").json()
    assert reply["player"]["username"] == "alpha" and reply["player"]["displayName"] == "Alpha" and reply["coverage"]["gamesStored"] == 4
    found = cards(client)["items"]
    assert [(g["outcome"], g["playerColor"], g["termination"], g["result"]) for g in found] == [
        ("loss", "black", "timeout", "1-0"), ("draw", "black", "agreed", "1/2-1/2"), ("win", "white", "checkmated", "1-0"), ("loss", "white", "resigned", "0-1")]
    assert found[0]["endTime"].endswith("Z") and found[0]["white"] == dict(name="Beta", rating=1504, result="win")
    assert {str(r.url) for r in provider.requests} <= {f"https://api.chess.com/pub/player/alpha{p}" for p in ("", "/games/archives", "/games/2026/01")}
    assert all("authorization" not in r.headers and "@" not in r.headers["user-agent"] for r in provider.requests)


def test_only_completed_standard_games_are_stored_and_the_rest_is_counted(client, provider):
    provider.add("2026-01", provider_game(1), provider_game(2, rules="chess960"), provider_game(3, golden.RESIGNED.replace("0-1", "*")), provider_game(4, golden.REFUSED["illegal move"][0]),
                 provider_game(5, results=("win", "resigned")), provider_game(6, white="Gamma"), dict(nonsense=True), provider_game(8, end=None) if False else provider_game(8, end_time=None))
    assert add(client).json()["coverage"]["skipped"] == dict(variant=1, unfinished=2, invalid=4)
    assert len(cards(client)["items"]) == 1


def test_unchanged_months_are_not_downloaded_again(client, provider):
    provider.add("2026-01", provider_game(1))
    add(client)
    provider.requests.clear()
    reply = client.post(f"{API}/players/alpha/sync", json={}).json()
    assert reply["months"] == [dict(month="2026-01", status="unchanged", added=0)]
    assert provider.requests[-1].headers["if-none-match"]
    provider.add("2026-01", provider_game(2))
    assert client.post(f"{API}/players/alpha/sync", json={}).json()["months"] == [dict(month="2026-01", status="updated", added=1)]
    assert len(cards(client)["items"]) == 2


def test_fresh_answers_are_reused_without_a_request(client, provider):
    provider.add("2026-01", provider_game(1))
    body = dict(games=[provider_game(1)])
    index = dict(archives=["https://api.chess.com/pub/player/alpha/games/2026/01"])
    provider.script = [None, *(httpx.Response(200, json=data, headers={"Cache-Control": "max-age=600"}) for data in (index, body))]
    add(client)
    provider.requests.clear()
    assert client.post(f"{API}/players/alpha/sync", json={}).json()["months"][0]["status"] == "fresh"
    assert provider.requests == []


def test_older_months_load_on_request(client, provider):
    for month in range(1, 8):
        provider.add(f"2025-{month:02}", *(provider_game(month * 100 + n, end=1_740_000_000 + month * 2_600_000) for n in range(2)))
    coverage = add(client).json()["coverage"]
    assert (coverage["monthsSynced"], coverage["oldestSynced"], coverage["hasOlder"]) == (4, "2025-04", True)
    reply = client.post(f"{API}/players/alpha/sync", json=dict(older=2)).json()
    assert [m["month"] for m in reply["months"]] == ["2025-03", "2025-02"]
    assert client.post(f"{API}/players/alpha/sync", json=dict(older=5)).json()["coverage"]["hasOlder"] is False
    assert client.post(f"{API}/players/alpha/sync", json=dict(months=["2019-01"])).json()["error"]["code"] == "MONTH_NOT_AVAILABLE"
    assert len(cards(client, "?limit=100")["items"]) == 14


def test_pages_are_stable_when_games_arrive(client, provider):
    provider.add("2026-01", *(provider_game(n, end=1_767_300_000 - n + n // 3 * 0) for n in range(1, 8)))  # all end in the same second
    add(client)
    first = cards(client, "?limit=3")
    provider.add("2026-01", provider_game(50))
    client.post(f"{API}/players/alpha/sync", json={})
    second = cards(client, f"?limit=3&cursor={first['nextCursor']}")
    third = cards(client, f"?limit=3&cursor={second['nextCursor']}")
    ids = [g["id"] for page in (first, second, third) for g in page["items"]]
    assert len(ids) == len(set(ids)) == 7 and third["nextCursor"] is None
    for bad in ("x", "bnVsbA", "WzEsMl0x"):
        assert cards(client, f"?cursor={bad}")["error"]["code"] == "INVALID_CURSOR"


def test_one_game_of_two_players_is_stored_once(client, provider):
    provider.add("2026-01", provider_game(1))
    add(client)
    provider.name = "beta"
    add(client, "beta")
    mine, other = cards(client)["items"][0], cards(client, name="beta")["items"][0]
    assert mine["id"] == other["id"] and (mine["outcome"], other["outcome"]) == ("loss", "win")
    assert client.delete(f"{API}/players/alpha").json() == {"deleted": 0}
    assert len(cards(client, name="beta")["items"]) == 1


def test_unknown_empty_and_invalid_players(client, provider):
    assert (add(client, "nobody").status_code, add(client, "nobody").json()["error"]["code"]) == (404, "PLAYER_NOT_FOUND")
    for name in ("a", "x" * 31, "a/b", "../etc", "a b", "é" * 4, "a%2fb"):
        assert add(client, name).json()["error"]["code"] == "INVALID_USERNAME", name
    reply = add(client).json()  # exists, never played
    assert reply["coverage"]["monthsAvailable"] == 0 and cards(client)["items"] == []


def test_rate_limit_is_respected_then_reported(client, provider, waits):
    provider.add("2026-01", provider_game(1))
    provider.script = [httpx.Response(429, headers={"Retry-After": "2"})]
    assert add(client).status_code == 200 and waits == [2.0]
    provider.script = [httpx.Response(429, headers={"Retry-After": b"\xb2"})]  # "²" passes isdigit() but is no number
    assert add(client).status_code == 200 and len(waits) == 2
    provider.script = [httpx.Response(429, headers={"Retry-After": "120"})]
    provider.name = "beta"
    reply = add(client, "beta")
    assert (reply.status_code, reply.headers["retry-after"], reply.json()["error"]["retryable"]) == (429, "120", True)
    assert len(waits) == 2  # a long pause is reported, not slept through


def test_retries_are_bounded(client, provider, waits):
    provider.script = [httpx.Response(503)] * 3
    reply = add(client)
    assert (reply.status_code, reply.json()["error"]["code"], len(provider.requests), len(waits)) == (502, "PROVIDER_ERROR", 3, 2)
    assert 0.5 <= waits[0] <= 1.5 and 1 <= waits[1] <= 3


def test_stored_games_work_offline(client, provider):
    provider.add("2026-01", provider_game(1))
    add(client)
    provider.offline = True
    assert add(client).json()["offline"] is True
    assert len(cards(client)["items"]) == 1
    failed = client.post(f"{API}/players/alpha/sync", json={})
    assert (failed.status_code, failed.json()["error"]["code"]) == (503, "OFFLINE")
    assert add(client, "beta").json()["error"]["code"] == "OFFLINE"
    assert client.get(f"{API}/players/alpha/games").json()["coverage"]["monthsSynced"] == 1


def test_failed_month_leaves_no_half_import(client, provider, monkeypatch):
    provider.add("2026-01", provider_game(1), provider_game(2))
    monkeypatch.setattr("app.services.games.outcome", lambda *_: 1 / 0)
    assert add(client).status_code == 500
    monkeypatch.undo()
    assert cards(client)["items"] == []
    add(client)
    assert len(cards(client)["items"]) == 2


def test_game_detail_and_moves(client, provider):
    provider.add("2026-01", provider_game(1))
    add(client)
    card = cards(client)["items"][0]
    with client.app.state.factory() as db:
        assert db.query(Move).count() == 0
    detail = client.get(f"{API}/games/{card['id']}?player=alpha").json()
    assert (detail["game"]["outcome"], len(detail["moves"]), detail["moves"][1]["clockMs"], detail["moves"][5]["clockMs"]) == ("loss", 6, 178500, None)
    assert detail["latestRunId"] is None and detail["initialFen"].startswith("rnbqkbnr")
    assert client.get(f"{API}/games/{card['id']}").json()["game"]["outcome"] is None
    with client.app.state.factory() as db:
        assert db.query(Move).count() == 6


def test_a_rating_in_other_digits_is_ignored(client):
    pgn = golden.MATE.replace("[Result", '[WhiteElo "\u00b2"]\n[BlackElo "\u0661\u0665\u0660\u0660"]\n[Result', 1)
    assert '[WhiteElo "\u00b2"]' in pgn
    reply = client.post(f"{API}/games/import-pgn", json=dict(pgn=pgn))
    assert reply.status_code in (200, 201), reply.text
    game = client.get(f"{API}/games/{reply.json()['id']}").json()["game"]
    assert (game["white"]["rating"], game["black"]["rating"]) == (None, None)


def test_pgn_import_is_separate_from_players(client, provider):
    provider.add("2026-01", provider_game(1))
    add(client)
    first = client.post(f"{API}/games/import-pgn", json=dict(pgn=golden.BLACK_FIRST))
    again = client.post(f"{API}/games/import-pgn", json=dict(pgn=golden.BLACK_FIRST + "\n\n"))
    assert (first.status_code, again.status_code, first.json()["id"] == again.json()["id"]) == (201, 200, True)
    assert len(cards(client)["items"]) == 1
    imported = client.get(f"{API}/games/imported").json()
    assert [(g["source"], g["outcome"], g["playerColor"]) for g in imported["items"]] == [("pgn", None, None)]
    for text, code in golden.REFUSED.values():
        assert client.post(f"{API}/games/import-pgn", json=dict(pgn=text)).json()["error"]["code"] == code


def test_archive_addresses_are_checked():
    good = "https://api.chess.com/pub/player/alpha/games/2026/01"
    assert chesscom.month_of(good, "alpha") == "2026-01"
    for bad in (good.replace("https", "http"), good.replace("api.chess.com", "api.chess.com.evil.example"), good.replace("api.chess.com", "x@api.chess.com"), good.replace("alpha", "beta"),
                good + "/../../x", good.replace("/01", "/13"), good.replace("api.chess.com", "api.chess.com:444")):
        assert chesscom.month_of(bad, "alpha") is None, bad


def test_redirects_are_not_followed(client, provider):
    provider.script = [httpx.Response(302, headers={"Location": "http://169.254.169.254/"})]
    assert add(client).json()["error"]["code"] == "PROVIDER_ERROR"
    assert len(provider.requests) == 1


@pytest.mark.parametrize("body", ["[]", "nonsense", '{"archives": "x"}'])
def test_strange_answers(client, provider, body):
    provider.script = [None, httpx.Response(200, text=body)]
    reply = add(client)
    assert reply.json().get("error", {}).get("code") == "PROVIDER_ERROR" or reply.json()["coverage"]["monthsAvailable"] == 0


@pytest.mark.parametrize("way", ["refresh", "import"])
def test_a_new_month_and_the_rest_of_the_last_one_are_found(client, provider, monkeypatch, way):
    clock = [calendar.timegm((2026, 1, 10, 12, 0, 0))]
    monkeypatch.setattr("app.services.games.now", lambda: clock[0])
    provider.add("2025-12", provider_game(100, end=clock[0] - 2_000_000))
    provider.add("2026-01", *(provider_game(n, end=clock[0] - 5000) for n in range(1, 40)))  # more than a first page
    add(client)
    provider.add("2026-01", provider_game(50, end=clock[0] + 1_000_000))  # later in January
    provider.add("2026-02", provider_game(200, end=clock[0] + 2_500_000))
    provider.add("2026-03", provider_game(300, end=clock[0] + 5_000_000))
    clock[0] = calendar.timegm((2026, 3, 20, 0, 0, 0))
    provider.requests.clear()
    reply = client.post(f"{API}/players/alpha/sync", json={}) if way == "refresh" else add(client)
    assert reply.json()["coverage"]["newestSynced"] == "2026-03"
    numbers = {int(game["url"].rsplit("/")[-1]) for game in cards(client, "?limit=100")["items"]}
    assert {50, 200, 300} <= numbers
    assert not [r for r in provider.requests if r.url.path.endswith("2025/12")] or way == "import"
    provider.requests.clear()
    client.post(f"{API}/players/alpha/sync", json={})
    assert [r.url.path[-7:] for r in provider.requests if "/games/2" in r.url.path] == ["2026/03"]  # the others are complete now


def test_a_game_opens_while_a_review_writes(client, provider, monkeypatch):
    """The other writer commits between the first read and the first write of the request."""
    provider.add("2026-01", provider_game(1))
    add(client)
    card = cards(client)["items"][0]["id"]
    factory, rows = client.app.state.factory, games.pgn.rows
    writers = []

    def slow(*args):
        def write():
            with factory.begin() as db:
                db.execute(text("UPDATE player SET display_name='x'"))
        writers.append(threading.Thread(target=write))
        writers[-1].start()
        writers[-1].join(1)
        return rows(*args)
    monkeypatch.setattr("app.services.games.pgn.rows", slow)
    reply = client.get(f"{API}/games/{card}?player=alpha")
    writers[0].join()
    assert reply.status_code == 200 and len(reply.json()["moves"]) == 6
