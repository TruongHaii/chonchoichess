"""Filters, counts and downloads for local days. Numbers are compared with a plain query of the database."""
import calendar
from datetime import datetime
from zoneinfo import ZoneInfo

import httpx
import pytest
from sqlalchemy import select

from app.db.models import AnalysisRun, Archive, Game, PlayerGame
from tests.conftest import provider_game
from tests.fixtures import golden

API = "/api/v1"
NOW = calendar.timegm((2026, 12, 11, 12, 0, 0))


def utc(*parts) -> int:
    return calendar.timegm((*parts, 0, 0, 0, 0)[:6])


@pytest.fixture
def clock(monkeypatch):
    time = [NOW]
    monkeypatch.setattr("app.services.games.now", lambda: time[0])
    return time


def add(client):
    return client.post(f"{API}/players/import", json=dict(username="alpha"))


def ask(client, path="games", **query):
    query = {"from" if k == "first" else "to" if k == "last" else k: v for k, v in query.items()}
    return client.get(f"{API}/players/alpha/{path}", params=query).json()


def cover(client, first, last, tz="UTC"):
    return client.post(f"{API}/players/alpha/cover", json={"from": first, "to": last, "tz": tz})


def numbers(reply):
    return [int(game["url"].rsplit("/")[-1]) for game in reply["items"]]


def months(provider):
    return [r.url.path.rsplit("/games/", 1)[1] for r in provider.requests if "/games/2" in r.url.path]


def at(number, moment, **changes):
    return provider_game(number, **changes) | dict(end_time=moment)


def test_games_around_midnight_belong_to_the_local_day(client, provider, clock):
    provider.add("2025-12", at(1, utc(2025, 12, 31, 16, 59, 59)), at(2, utc(2025, 12, 31, 17)))
    provider.add("2026-01", at(3, utc(2026, 1, 1, 16, 59, 59)), at(4, utc(2026, 1, 1, 17)))
    provider.add("2026-04", at(5, utc(2026, 4, 5, 13, 30)))   # 23:30 in Melbourne, the 25th hour of that day
    provider.add("2026-10", at(6, utc(2026, 10, 4, 13, 30)))  # 00:30 on the next day, after 23 hours
    add(client), cover(client, "2025-12-01", "2026-12-11")
    one = lambda day, tz: numbers(ask(client, first=day, last=day, tz=tz))
    assert one("2026-01-01", "Asia/Ho_Chi_Minh") == [3, 2] and one("2026-01-01", "UTC") == [4, 3] and one("2025-12-31", "Asia/Ho_Chi_Minh") == [1]
    assert one("2026-04-05", "Australia/Melbourne") == [5] and one("2026-04-06", "Australia/Melbourne") == []
    assert one("2026-10-04", "Australia/Melbourne") == [] and one("2026-10-05", "Australia/Melbourne") == [6]
    for tz in ("Asia/Ho_Chi_Minh", "Australia/Melbourne", "UTC"):
        for month in ("2025-12", "2026-01", "2026-04", "2026-10"):
            found = ask(client, "calendar", month=month, tz=tz)
            assert found["coverage"]["complete"]
            for day in found["days"]:
                assert day["count"] == len(one(day["date"], tz)), (tz, day)


def many(provider):
    """80 games in two months, with every mix of result, side, speed and rival."""
    results = [("win", "resigned"), ("resigned", "win"), ("agreed", "agreed")]
    texts = [golden.MATE, golden.RESIGNED, golden.CASTLING]
    for n in range(1, 81):
        white = n % 2 == 0
        rival = ("Beta", "Betamax", "Gamma_1")[n % 5 % 3]
        kind = n % 3
        codes = ("win", "checkmated") if kind == 0 else results[kind]
        month = 11 + n % 2
        provider.add(f"2026-{month}", at(n, utc(2026, month, 1 + n % 10, n % 24), pgn=texts[kind], results=codes, white="Alpha" if white else rival, black=rival if white else "Alpha",
                                         time_class=("bullet", "blitz", "rapid", "daily")[n // 2 % 4]))


def test_combined_filters_equal_a_plain_query(client, provider, clock):
    many(provider)
    add(client), cover(client, "2026-11-01", "2026-12-11")
    with client.app.state.factory.begin() as db:
        for index, game in enumerate(db.scalars(select(Game).order_by(Game.id))):
            if index % 4 == 0:
                db.add(AnalysisRun(id=f"run{index}", game_id=game.id, status="completed" if index % 8 == 0 else "failed", preset="quick", engine_json={}, profile_json={}, versions_json={}, input_hash="x", cache_key=f"c{index}", total=1, created_at=1))
    with client.app.state.factory() as db:
        rows = [(game, link, {r.status for r in db.scalars(select(AnalysisRun).where(AnalysisRun.game_id == game.id))}) for game, link in db.execute(select(Game, PlayerGame).join(PlayerGame))]
    assert len(rows) == 80
    place, seen = ZoneInfo("Asia/Ho_Chi_Minh"), 0
    for outcome in (None, "win", "loss", "draw", "unknown"):
        for side in (None, "white", "black"):
            for speed in (None, "bullet", "rapid"):
                for review in (None, "analyzed", "unreviewed"):
                    for rival in ("", "BETA", "a_1"):
                        for days in (None, ("2026-11-03", "2026-12-04")):
                            def fits(game, link, states):
                                name = game.black_name if link.player_color == "white" else game.white_name
                                day = str(datetime.fromtimestamp(game.end_time_utc, place).date())
                                return (outcome in (None, link.derived_outcome) and side in (None, link.player_color) and speed in (None, game.time_class) and rival.lower() in name.lower()
                                        and (review is None or ("completed" in states) == (review == "analyzed")) and (days is None or days[0] <= day <= days[1]))
                            wanted = sorted(((g.end_time_utc, g.id) for g, link, states in rows if fits(g, link, states)), reverse=True)
                            query = {k: v for k, v in dict(outcome=outcome, side=side, timeClass=speed, review=review, opponent=rival, tz="Asia/Ho_Chi_Minh").items() if v}
                            reply = ask(client, limit=100, **query, **(dict(first=days[0], last=days[1]) if days else {}))
                            assert [g["id"] for g in reply["items"]] == [name for _, name in wanted]
                            assert reply["totals"]["total"] == len(wanted) == sum(reply["totals"][k] for k in ("wins", "draws", "losses"))
                            if days is None:
                                found = [ask(client, "calendar", month=m, **query) for m in ("2026-11", "2026-12")]
                                assert sum(day["count"] for month in found for day in month["days"]) == len(wanted)
                            seen += 1
    assert seen == 5 * 3 * 3 * 3 * 3 * 2


@pytest.mark.parametrize("sort", ["newest", "oldest"])
def test_pages_follow_the_order_and_a_cursor_fits_one_list_only(client, provider, clock, sort):
    many(provider)
    add(client), cover(client, "2026-11-01", "2026-12-11")
    ids, cursor = [], {}
    while True:
        page = ask(client, limit=7, sort=sort, **cursor)
        ids += numbers(page)
        if not page["nextCursor"]:
            break
        cursor = dict(cursor=page["nextCursor"])
        if len(ids) == 14:
            provider.add("2026-12", at(500, utc(2026, 12, 1)), at(501, utc(2026, 12, 11, 11)))
            client.post(f"{API}/players/alpha/sync", json={})
    assert len(ids) == len(set(ids)) and set(range(1, 81)) <= set(ids)
    every = numbers(ask(client, limit=100, sort=sort))
    assert [n for n in every if n in ids] == ids
    for change in (dict(outcome="win"), dict(sort="oldest" if sort == "newest" else "newest"), dict(opponent="b"), dict(first="2026-11-01", last="2026-11-30"), dict(tz="Asia/Tokyo")):
        assert ask(client, **({"sort": sort} | cursor | change))["error"]["code"] == "INVALID_CURSOR", change


def test_the_oldest_month_is_local(client, provider, clock):
    """The first game of the oldest UTC month can fall on the last day of the month before, west of UTC."""
    provider.add("2025-01", at(1, utc(2025, 1, 1, 0, 30)))
    provider.add("2025-02", at(2, utc(2025, 2, 15)))
    add(client)
    oldest = {tz: ask(client, "calendar", month="2025-02", tz=tz)["oldestMonth"] for tz in ("America/Los_Angeles", "Asia/Ho_Chi_Minh", "UTC")}
    assert oldest == {"America/Los_Angeles": "2024-12", "Asia/Ho_Chi_Minh": "2025-01", "UTC": "2025-01"}


def test_a_month_is_downloaded_when_it_is_asked_for_and_never_called_empty_before(client, provider, clock):
    for month in range(1, 12):
        provider.add(f"2025-{month:02}", at(month, utc(2025, month, 15)))
    for month in range(8, 13):
        provider.add(f"2026-{month:02}", *(at(month * 100 + n, utc(2026, month, 3)) for n in range(10)))
    add(client)
    before = ask(client, "calendar", month="2025-02", tz="Asia/Ho_Chi_Minh")
    assert before["coverage"] == dict(complete=False, notLoaded=2, failed=0, stale=0) and before["oldestMonth"] == "2025-01"  # it begins in January in UTC
    assert not any(day["known"] or day["count"] for day in before["days"])
    provider.requests.clear()
    assert ask(client, first="2025-02-01", last="2025-02-28", tz="Asia/Ho_Chi_Minh")["period"]["complete"] is False and provider.requests == []
    assert cover(client, "2025-02-01", "2025-02-28", "Asia/Ho_Chi_Minh").json() == dict(loaded=2, remaining=0)
    assert months(provider) == ["2025/02", "2025/01"]
    after = ask(client, "calendar", month="2025-02", tz="Asia/Ho_Chi_Minh")
    assert all(day["known"] for day in after["days"]) and [day["date"] for day in after["days"] if day["count"]] == ["2025-02-15"]
    provider.requests.clear()
    assert cover(client, "2025-02-01", "2025-02-28", "Asia/Ho_Chi_Minh").json() == dict(loaded=0, remaining=0) and provider.requests == []
    assert cover(client, "2024-01-01", "2024-12-31").json() == cover(client, "2027-01-01", "2027-12-31").json() == dict(loaded=0, remaining=0)


def test_a_long_period_loads_in_bounded_parts(client, provider, clock):
    for year in (2024, 2025):
        for month in range(1, 13):
            provider.add(f"{year}-{month:02}", at(year * 100 + month, utc(year, month, 15)))
    add(client)
    provider.requests.clear()
    left = cover(client, "2024-01-01", "2026-12-11").json()
    assert left["loaded"] == 12 and left["remaining"] > 0 and months(provider) == sorted(months(provider), reverse=True)
    assert cover(client, "2024-01-01", "2026-12-11").json() == dict(loaded=left["remaining"], remaining=0)
    assert ask(client, first="2024-01-01", last="2026-12-11")["totals"]["total"] == 24


def test_a_failed_download_is_reported_and_keeps_what_came_before_it(client, provider, clock):
    for month in range(1, 8):
        provider.add(f"2026-{month:02}", at(month, utc(2026, month, 15)))
    add(client)  # loads April to July
    provider.script = [None, httpx.Response(429, headers={"Retry-After": "90"})]
    reply = cover(client, "2026-01-01", "2026-07-31")
    assert (reply.status_code, reply.json()["error"]["code"], reply.headers["retry-after"]) == (429, "RATE_LIMITED", "90")
    found = ask(client, "calendar", month="2026-02")
    assert found["coverage"] == dict(complete=False, notLoaded=0, failed=1, stale=0) and not any(day["known"] for day in found["days"])
    assert ask(client, first="2026-01-01", last="2026-07-31")["period"] == dict(complete=False, notLoaded=1, failed=1, stale=0)
    assert ask(client, "calendar", month="2026-03")["coverage"]["complete"]
    assert cover(client, "2026-01-01", "2026-07-31").json() == dict(loaded=2, remaining=0)
    assert ask(client, first="2026-01-01", last="2026-07-31")["totals"]["total"] == 7
    with client.app.state.factory() as db:
        assert {row.status for row in db.scalars(select(Archive))} == {"synced"}


def test_the_running_month_is_brought_up_to_date(client, provider, clock):
    provider.add("2026-12", at(1, NOW - 3600))
    add(client)
    provider.add("2026-12", at(2, NOW + 600))  # later on the same day
    clock[0] += 3600
    today = lambda day="2026-12-11": ask(client, first=day, last=day)
    assert today()["period"]["stale"] == 1 and numbers(today()) == [1]
    cover(client, "2026-12-11", "2026-12-11")
    assert numbers(today()) == [2, 1] and today()["period"]["complete"]
    provider.requests.clear()
    cover(client, "2026-12-11", "2026-12-11")
    assert provider.requests == []  # not again right away
    provider.add("2027-01", at(3, utc(2027, 1, 3, 9)))
    clock[0] = utc(2027, 1, 3, 12)
    assert today("2027-01-03")["period"]["notLoaded"] == 1
    cover(client, "2027-01-03", "2027-01-03")
    assert numbers(today("2027-01-03")) == [3]  # a month that the stored list did not have yet
    assert today("2026-12-20")["period"]["stale"] == 1
    provider.offline = True
    assert cover(client, "2026-12-20", "2026-12-20").json()["error"]["code"] == "OFFLINE"
    assert today("2026-12-20")["period"]["stale"] == 1 and today("2026-12-05")["period"]["complete"]


def test_the_open_game_is_compared_with_the_filters(client, provider, clock):
    provider.add("2026-12", at(1, utc(2026, 12, 2)))
    add(client)
    name = ask(client)["items"][0]["id"]
    assert ask(client, f"games/{name}/match") == ask(client, f"games/{name}/match", side="white", first="2026-12-02", last="2026-12-02") == dict(matches=True)
    assert ask(client, f"games/{name}/match", outcome="win") == ask(client, "games/unknown/match") == dict(matches=False)


@pytest.mark.parametrize("query", ["from=2026-01-01", "to=2026-01-01", "from=2026-01-02&to=2026-01-01", "from=2026-02-30&to=2026-03-01", "from=1&to=2", "from=0002-01-01&to=2026-01-01", "tz=Mars/X", "tz=../x",
                                   "outcome=none", "side=red", "timeClass=hyper", "sort=x", "review=x", "limit=0", "limit=101", "start=1&end=2", f"opponent={'x' * 41}"])
def test_wrong_filters_are_refused(client, provider, query):
    add(client)
    assert client.get(f"{API}/players/alpha/games?{query}").status_code == 422
    if "limit" not in query and "sort" not in query:
        assert client.get(f"{API}/players/alpha/calendar?month=2026-01&{query}").status_code == 422 or query.startswith(("from=2026", "to="))


def test_calendar_months_are_checked(client, provider):
    add(client)
    for month in ("2026-13", "2026-1", "x", "0001-01"):
        assert client.get(f"{API}/players/alpha/calendar?month={month}").status_code == 422
    assert client.get(f"{API}/players/nobody/calendar?month=2026-01").json()["error"]["code"] == "PLAYER_NOT_IMPORTED"
