"""Shared by the coach and practice tests: a player whose reviewed games contain real mistakes."""
import time

from tests.conftest import provider_game
from tests.fixtures import golden

API = "/api/v1"
# The Blackburne Shilling trap. With the material-counting test engine, White's 4.Nxe5 is a mistake (4.Nxd4 wins a
# knight) and 6.Rf1 a blunder; Black mates on move 7.
TRAP = golden.game("1. e4 e5 2. Nf3 Nc6 3. Bc4 Nd4 4. Nxe5 Qg5 5. Nxf7 Qxg2 6. Rf1 Qxe4+ 7. Be2 Nf3#", "0-1", Termination="Beta won by checkmate")


def player(client, provider, games: int = 1, name: str = "alpha") -> list[tuple[str, str]]:
    """Imports `games` trap games of the player as White and reviews each. Returns (game id, review id) pairs."""
    provider.add("2026-01", *(provider_game(n + 1, TRAP, results=("checkmated", "win")) for n in range(games)))
    assert client.post(f"{API}/players/import", json=dict(username=name)).is_success
    out = []
    for item in client.get(f"{API}/players/{name}/games").json()["items"]:
        begun = client.post(f"{API}/games/{item['id']}/analyses", json={}).json()
        client.app.state.jobs.wait(begun["id"])
        out.append((item["id"], begun["id"]))
    return out


def answer(client, reply) -> dict:
    found = reply.json() if hasattr(reply, "json") else reply
    for _ in range(400):
        if found["status"] not in ("queued", "running"):
            return found
        time.sleep(.025)
        found = client.get(f"{API}/coach/questions/{found['id']}").json()
    raise AssertionError("the coach did not answer")


def ask(client, **body) -> dict:
    reply = client.post(f"{API}/coach/questions", json=body)
    assert reply.status_code == 202, reply.text
    return answer(client, reply)
