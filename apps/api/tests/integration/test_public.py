"""Milestone 5: the public copy. Strangers share public games and reviews, never each other's data, and never the
owner's actions."""
import dataclasses
import threading
import time

from fastapi.testclient import TestClient
import httpx
import pytest

from app import public
from app.db.models import SavedMove, TrainingItem, Visitor, VisitorGame
from app.main import create
from tests.coach_helpers import API, TRAP
from tests.conftest import ScriptedEngine, provider_game
from tests.fixtures import golden

SITE = "https://chonchoichess.com"


@pytest.fixture
def site(config):
    return dataclasses.replace(config, public=True, public_origin=SITE, queue=5)


@pytest.fixture
def app(site, provider, scripted):
    return create(site, transport=httpx.MockTransport(provider), make_engine=lambda: scripted, sleep=lambda s: None)


@pytest.fixture
def first(app):
    with TestClient(app, base_url=SITE) as running:
        yield running


@pytest.fixture
def second(app, first):
    return TestClient(app, base_url=SITE)  # another browser: its own cookies, the same running site


def mine(client, provider, n=1):
    provider.add("2026-01", *(provider_game(k + 1, TRAP, results=("checkmated", "win")) for k in range(n)))
    assert client.post(f"{API}/players/import", json=dict(username="alpha")).is_success
    return [g["id"] for g in client.get(f"{API}/players/alpha/games").json()["items"]]


def reviewed(client, game):
    begun = client.post(f"{API}/games/{game}/analyses", json={}).json()
    client.app.state.jobs.wait(begun["id"])
    return begun["id"]


def test_only_the_public_name_and_this_computer_are_answered(first):
    assert first.get(f"{API}/health").json()["mode"] == "public"
    assert first.get(f"{API}/health", headers={"host": "evil.example"}).json()["error"]["code"] == "FORBIDDEN_HOST"
    assert first.get(f"{API}/health", headers={"host": "127.0.0.1:8200"}).status_code == 200  # the owner's own checks
    other = first.post(f"{API}/players/import", json=dict(username="alpha"), headers={"origin": "https://evil.example"})
    assert other.json()["error"]["code"] == "FORBIDDEN_ORIGIN"
    assert first.post(f"{API}/games/import-pgn", json=dict(pgn=golden.MATE), headers={"origin": SITE}).status_code == 201


def test_the_owners_site_still_refuses_the_public_name(client):
    assert client.get(f"{API}/health").json()["mode"] == "local"
    assert client.get(f"{API}/health", headers={"host": "chonchoichess.com"}).json()["error"]["code"] == "FORBIDDEN_HOST"


def test_each_browser_gets_a_private_cookie(first):
    reply = first.get(f"{API}/health")
    cookie = reply.headers["set-cookie"]
    assert cookie.startswith(f"{public.COOKIE}=") and "HttpOnly" in cookie and "Secure" in cookie and "SameSite=lax" in cookie.replace("Lax", "lax")
    assert "max-age=31536000" in reply.headers["strict-transport-security"]
    assert "set-cookie" not in first.get(f"{API}/health").headers  # kept, not replaced on every request


@pytest.mark.parametrize("method, path", [("DELETE", "/players/alpha"), ("GET", "/resources"), ("GET", "/export"), ("DELETE", "/analyses/x"),
                                          ("GET", "/coach"), ("POST", "/coach/questions"), ("GET", "/coach/history"), ("DELETE", "/coach/history"),
                                          ("GET", "/coach/export"), ("GET", "/coach/questions/x"), ("POST", "/coach/questions/x/cancel")])
def test_the_owners_actions_do_not_exist_on_the_public_site(first, method, path):
    reply = first.request(method, f"{API}{path}", json={} if method == "POST" else None)
    assert reply.status_code == 403 and reply.json()["error"]["code"] == "NOT_ON_PUBLIC_SITE"


def test_visitors_never_see_or_change_each_others_data(first, second, provider):
    game, = mine(first, provider)
    reviewed(first, game)
    pgn = first.post(f"{API}/games/import-pgn", json=dict(pgn=golden.MATE)).json()["id"]
    assert [g["id"] for g in first.get(f"{API}/games/imported").json()["items"]] == [pgn]
    assert second.get(f"{API}/games/imported").json()["items"] == []
    assert second.delete(f"{API}/games/{pgn}").json()["error"]["code"] == "GAME_NOT_FOUND"

    saved = first.post(f"{API}/saved-moves", json=dict(gameId=game, ply=3, note="mine")).json()
    notes = lambda c: [m["note"] for m in c.get(f"{API}/saved-moves", params=dict(gameId=game)).json()["items"] if m["note"]]
    assert notes(first) == ["mine"] and notes(second) == []
    assert second.delete(f"{API}/saved-moves/{saved['id']}").json()["error"]["code"] == "SAVED_MOVE_NOT_FOUND"

    item = first.post(f"{API}/players/alpha/practice").json()["items"][0]
    assert second.get(f"{API}/players/alpha/practice").json()["items"] == []
    assert second.post(f"{API}/practice/{item['id']}/reveal").json()["error"]["code"] == "TRAINING_NOT_FOUND"
    assert second.post(f"{API}/practice/{item['id']}/attempts", json=dict(move="Nxd4")).json()["error"]["code"] == "TRAINING_NOT_FOUND"
    built = second.post(f"{API}/players/alpha/practice").json()["items"]  # their own copy of the same positions, from the shared review
    assert built and {i["id"] for i in built}.isdisjoint({item["id"]}) and {i["state"] for i in built} == {"new"}
    assert second.delete(f"{API}/players/alpha/practice").json() == dict(deleted=len(built))
    assert [i["id"] for i in first.get(f"{API}/players/alpha/practice").json()["items"]][0] == item["id"]
    assert first.delete(f"{API}/games/{pgn}").json() == dict(deleted=1) and first.get(f"{API}/games/imported").json()["items"] == []


def test_two_visitors_who_import_the_same_pgn_each_keep_it(first, second):
    one = first.post(f"{API}/games/import-pgn", json=dict(pgn=golden.MATE)).json()["id"]
    two = second.post(f"{API}/games/import-pgn", json=dict(pgn=golden.MATE)).json()["id"]
    assert one == two
    assert first.delete(f"{API}/games/{one}").json() == dict(deleted=1)
    assert [g["id"] for g in second.get(f"{API}/games/imported").json()["items"]] == [two]
    assert second.get(f"{API}/games/{two}").status_code == 200


def test_reviews_are_shared_but_only_quick_and_standard_without_a_forced_rerun(first, second, provider):
    game, = mine(first, provider)
    run = reviewed(first, game)
    again = second.post(f"{API}/games/{game}/analyses", json={})
    assert again.status_code == 200 and again.json()["id"] == run and again.json()["cacheHit"]
    for body in (dict(preset="deep"), dict(force=True)):
        refused = second.post(f"{API}/games/{game}/analyses", json=body)
        assert refused.status_code == 403 and refused.json()["error"]["code"] == "NOT_ON_PUBLIC_SITE"


def test_one_review_at_a_time_per_visitor_and_only_its_owner_cancels_it(site, provider):
    hold = threading.Event()
    app = create(site, transport=httpx.MockTransport(provider), make_engine=lambda: ScriptedEngine(hold), sleep=lambda s: None)
    with TestClient(app, base_url=SITE) as first:
        second = TestClient(app, base_url=SITE)
        one, two = mine(first, provider, 2)
        run = first.post(f"{API}/games/{one}/analyses", json={}).json()["id"]
        busy = first.post(f"{API}/games/{two}/analyses", json={})
        assert busy.status_code == 429 and busy.json()["error"]["code"] == "REVIEW_ACTIVE"
        assert second.post(f"{API}/games/{two}/analyses", json={}).status_code == 202
        assert second.post(f"{API}/analyses/{run}/cancel").json()["error"]["code"] == "NOT_YOURS"
        assert first.post(f"{API}/analyses/{run}/cancel").json()["status"] in ("cancelled", "running")
        hold.set()


def test_downloads_are_limited_per_visitor_with_a_time_to_wait(first, second, provider):
    first.app.state.limits.rules["import"] = (2, 3600)
    mine(first, provider)
    assert first.post(f"{API}/players/import", json=dict(username="alpha")).is_success
    limited = first.post(f"{API}/players/import", json=dict(username="alpha"))
    assert limited.status_code == 429 and limited.json()["error"]["code"] == "TOO_MANY_REQUESTS" and 0 < int(limited.headers["retry-after"]) <= 3600
    assert second.post(f"{API}/players/import", json=dict(username="alpha")).is_success  # another visitor is not held


def test_one_address_cannot_escape_the_limit_by_dropping_its_cookie(first, app):
    first.app.state.limits.rules["import"] = (2, 3600)
    for n in range(public.PER_ADDRESS * 2 + 2):
        fresh = TestClient(app, base_url=SITE)
        reply = fresh.post(f"{API}/games/import-pgn", json=dict(pgn=golden.MATE))
        if reply.status_code == 429:
            break
    assert reply.status_code == 429 and n == public.PER_ADDRESS * 2  # the address allows a few visitors behind one router


def test_the_visitor_address_comes_from_cloudflare_only_through_this_computer():
    assert public.address("127.0.0.1", {"cf-connecting-ip": "203.0.113.9"}) == "203.0.113.9"
    assert public.address("198.51.100.4", {"cf-connecting-ip": "203.0.113.9"}) == "198.51.100.4"
    assert public.address("127.0.0.1", {}) == "127.0.0.1"


def test_visitor_data_is_forgotten_after_thirty_days_without_a_visit(first, second, provider):
    game, = mine(first, provider)
    reviewed(first, game)
    for c in (first, second):
        c.post(f"{API}/games/import-pgn", json=dict(pgn=golden.MATE))
        c.post(f"{API}/saved-moves", json=dict(gameId=game, ply=3, note="n"))
        c.post(f"{API}/players/alpha/practice")
    factory = first.app.state.factory
    with factory.begin() as db:
        old = db.query(Visitor).order_by(Visitor.first_seen).first()
        old.last_seen = int(time.time()) - 31 * 86400
        gone = old.profile
    assert public.forget(factory) == 1
    with factory() as db:
        for model in (SavedMove, TrainingItem, VisitorGame):
            assert not db.query(model).filter(model.profile == gone).count()
            assert db.query(model).filter(model.profile != gone, model.profile != "local").count()
        assert db.query(Visitor).count() == 1


def test_head_requests_cannot_reach_the_owners_actions(first):
    """The server answers HEAD for every GET route, so the owner's pages are refused for both."""
    for path in ("/export", "/resources", "/coach"):
        assert first.head(f"{API}{path}").status_code == 403


def test_the_public_copy_never_opens_the_owners_database():
    """Its cleanup removes PGN games that no visitor keeps, so on the owner's data it would delete the owner's games."""
    from app.settings import ROOT, Settings
    with pytest.raises(ValueError, match="own database"):
        Settings(public=True, public_origin=SITE, database=ROOT / ".runtime/chess-lab.sqlite")


def test_the_app_files_are_served_so_phones_can_install_the_site(site, provider, scripted):
    site.web_dist.mkdir()
    (site.web_dist / "index.html").write_text("<title>site</title>")
    (site.web_dist / "manifest.webmanifest").write_text('{"name": "Chốn Chơi Chess"}')
    (site.web_dist / "sw.js").write_text("self.addEventListener('fetch', () => {});")
    app = create(site, transport=httpx.MockTransport(provider), make_engine=lambda: scripted, sleep=lambda s: None)
    with TestClient(app, base_url=SITE) as client:
        manifest = client.get("/manifest.webmanifest")
        assert manifest.status_code == 200 and manifest.headers["content-type"].startswith("application/manifest+json")
        worker = client.get("/sw.js")
        assert "javascript" in worker.headers["content-type"] and worker.headers["cache-control"] == "no-cache"  # a new version is seen at once
        assert client.get("/download").text == "<title>site</title>"  # the page itself belongs to the website
