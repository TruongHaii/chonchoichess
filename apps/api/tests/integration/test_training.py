"""Practice positions and the study plan, from the player's own reviewed games."""
import json

from fastapi.testclient import TestClient
import httpx
import pytest

from app.analysis.engine import Line, Search
from app.analysis.scoring import Eval
from app.main import create
from tests.coach_helpers import API, ask, player
from tests.conftest import ORIGIN


def build(client) -> list[dict]:
    reply = client.post(f"{API}/players/alpha/practice").json()
    return reply["items"]


def at(items, ply) -> dict:
    return next(i for i in items if i["ply"] == ply)


class Judge:
    """An engine that gives every searched move the same evaluation, to test acceptance of a new answer."""

    def __init__(self, white_cp: int):
        self.white_cp, self.roots = white_cp, []

    def start(self):
        pass

    def close(self):
        pass

    def search(self, board, budget, multipv=1, root=None, cancelled=lambda: False):
        self.roots.append([m.uci() for m in root or []])
        return Search((Line(root[0], Eval("cp", whiteCp=self.white_cp, depth=budget.depth), (root[0],)),), budget.depth, 1, 1, budget.depth)


def test_items_come_from_the_players_own_missed_chances_and_hide_their_answers(client, provider):
    player(client, provider)
    items = build(client)
    assert sorted(i["ply"] for i in items) == [7, 11]  # White's mistake and blunder; Black's moves are not alpha's
    assert all(i["side"] == "white" and i["state"] == "new" and i["solutions"] is None and i["played"] is None for i in items)
    text = json.dumps(client.get(f"{API}/players/alpha/practice").json())
    assert "Nxd4" not in text and "f3d4" not in text and "Nxe5" not in text  # no answer and no played move before an attempt
    assert client.post(f"{API}/players/alpha/practice").json()["added"] == 0  # built once


def test_hints_go_from_theme_to_piece_to_square_and_never_give_the_move(client, provider):
    player(client, provider)
    item = at(build(client), 7)
    levels = [client.post(f"{API}/practice/{item['id']}/hint").json() for _ in range(4)]
    assert [h["level"] for h in levels] == [1, 2, 3, 3]
    last = levels[-1]["hints"]
    assert [h["kind"] for h in last] == ["motif", "piece", "from"] and last[1]["value"] == "knight" and last[2]["value"] == "f3"
    assert "d4" not in json.dumps(levels)


def test_the_played_move_is_wrong_a_stored_solution_is_right_and_then_shown(client, provider):
    player(client, provider)
    item = at(build(client), 7)
    wrong = client.post(f"{API}/practice/{item['id']}/attempts", json=dict(move="Nxe5")).json()
    assert wrong["verdict"] == "wrong" and wrong["item"]["state"] == "tried" and wrong["item"]["solutions"] is None
    assert client.post(f"{API}/practice/{item['id']}/attempts", json=dict(move="Qh8")).status_code == 422
    right = client.post(f"{API}/practice/{item['id']}/attempts", json=dict(move="f3d4")).json()
    assert right["verdict"] == "correct" and right["verifiedBy"] == "stored" and right["san"] == "Nxd4"
    shown = right["item"]
    assert shown["state"] == "solved" and shown["played"] == "Nxe5" and shown["solutions"][0]["san"] == "Nxd4" and shown["solutions"][0]["line"][0] == "Nxd4"
    assert [a["verdict"] for a in shown["attempts"]] == ["wrong", "correct"]


def test_a_new_answer_is_accepted_only_after_the_engine_checks_it(client, provider):
    player(client, provider)
    item = at(build(client), 7)
    stored = {s["uci"] for s in client.post(f"{API}/practice/{item['id']}/reveal").json()["solutions"]}
    other = next(m for m in ("h2h3", "a2a3", "d2d3") if m not in stored)
    fresh = at(build(client), 11)  # a second item, still hidden
    client.app.state.lend = lambda: Judge(-2000)  # the engine finds the move bad
    worse = client.post(f"{API}/practice/{fresh['id']}/attempts", json=dict(move="h2h3")).json()
    assert worse["verdict"] == "wrong" and worse["verifiedBy"] == "engine"
    judge = Judge(5000)
    client.app.state.lend = lambda: judge
    better = client.post(f"{API}/practice/{fresh['id']}/attempts", json=dict(move="a2a3")).json()
    assert better["verdict"] == "correct" and better["verifiedBy"] == "engine" and judge.roots == [["a2a3"]]
    added = better["item"]["solutions"][-1]
    assert added["uci"] == "a2a3" and added["verifiedBy"] == "engine" and added["depth"] == 16
    assert other  # the first item was revealed, not solved
    assert client.get(f"{API}/players/alpha/practice").json()["items"][0]["state"] in ("revealed", "solved")


def test_without_an_engine_a_new_answer_is_neither_right_nor_wrong(client, provider):
    player(client, provider)
    item = at(build(client), 7)
    client.app.state.lend = None
    found = client.post(f"{API}/practice/{item['id']}/attempts", json=dict(move="h3")).json()
    assert found["verdict"] == "unverified" and found["verifiedBy"] == "none" and found["item"]["state"] == "new" and found["item"]["solutions"] is None


def test_a_revealed_item_is_never_counted_as_solved(client, provider):
    player(client, provider)
    item = at(build(client), 7)
    revealed = client.post(f"{API}/practice/{item['id']}/reveal").json()
    assert revealed["state"] == "revealed" and revealed["solutions"]
    after = client.post(f"{API}/practice/{item['id']}/attempts", json=dict(move="Nxd4")).json()
    assert after["verdict"] == "correct" and after["item"]["state"] == "revealed"
    assert client.get(f"{API}/players/alpha/plan").json()["practice"]["solved"] == 0


def test_practice_and_coach_answers_survive_a_restart_and_can_be_cleared(config, provider, scripted):
    with TestClient(create(config, transport=httpx.MockTransport(provider), make_engine=lambda: scripted), base_url=ORIGIN) as first:
        (game, run), = player(first, provider)
        item = at(build(first), 7)
        first.post(f"{API}/practice/{item['id']}/attempts", json=dict(move="Nxd4"))
        asked = ask(first, kind="game", gameId=game, runId=run, language="vi")
    with TestClient(create(config, transport=httpx.MockTransport(provider), make_engine=lambda: scripted), base_url=ORIGIN) as second:
        kept = second.get(f"{API}/players/alpha/practice").json()["items"]
        assert at(kept, 7)["state"] == "solved" and len(at(kept, 7)["attempts"]) == 1
        assert [m["id"] for m in second.get(f"{API}/coach/history", params=dict(gameId=game)).json()["items"]] == [asked["id"]]
        assert second.delete(f"{API}/players/alpha/practice").json() == dict(deleted=2)
        assert second.delete(f"{API}/coach/history").json() == dict(deleted=1)
        assert second.get(f"{API}/players/alpha/practice").json()["items"] == []


@pytest.mark.parametrize("count, enough", [(4, False), (5, True)])
def test_the_plan_names_weaknesses_only_with_five_reviewed_games(client, provider, count, enough):
    player(client, provider, games=count)
    plan = client.get(f"{API}/players/alpha/plan").json()
    assert plan["sample"]["reviewed"] == count and plan["sample"]["stored"] == count and plan["sample"]["enough"] is enough and plan["sample"]["minimum"] == 5
    assert len(plan["days"]) == 7 and plan["days"][-1] == dict(day=7, focus="review", task="replay")
    assert plan["mistakes"]["categories"]["mistake"] == count and plan["mistakes"]["perGame"] > 0
    if enough:
        assert plan["weaknesses"] and all(w["games"] <= count for w in plan["weaknesses"])
        kinds = {w["kind"] for w in plan["weaknesses"]}
        assert kinds <= {"phase", "blunders", "motif", "clock"}
    else:
        assert plan["weaknesses"] == [] and all(d["focus"] == "review" for d in plan["days"])
    found = ask(client, kind="plan", player="alpha", language="vi")
    assert found["validation"] == "template" and str(count) in found["answer"]["summary"]
    assert "hệ số" in " ".join(found["answer"]["uncertainties"])  # no rating promise



def test_the_export_holds_no_answer_of_a_position_not_yet_solved_or_revealed(client, provider):
    player(client, provider)
    items = build(client)
    shown = at(items, 7)
    client.post(f"{API}/practice/{shown['id']}/reveal")
    exported = {i["id"]: i for i in client.get(f"{API}/coach/export").json()["practice"]}
    assert exported[shown["id"]]["solutions"]
    assert all(i["solutions"] is None for key, i in exported.items() if key != shown["id"] and i["state"] in ("new", "tried"))
    assert any(i["state"] == "new" for i in exported.values())
