"""Playing style over a player's games: counted by hand on three short games, each played once with White and once with Black."""
import pytest

from tests.conftest import provider_game

API = "/api/v1"
ITALIAN = "1. e4 e5 2. Nf3 Nc6 3. Bc4 Bc5 4. O-O Nf6 5. d3 d6 6. c3 O-O 7. Bg5 h6 8. Bh4 g5 9. Bg3 Bg4 10. h3 Bh5 11. Qb3 Qd7 12. Nbd2 a6"
QUEENS_OFF = "1. d4 d5 2. c4 dxc4 3. Qa4+ Qd7 4. Qxc4 Qc6 5. Qxc6+ Nxc6 6. Nf3 e6 7. e3 Nf6 8. Bd3 Bd6 9. O-O O-O 10. Nc3 b6 11. b3 Bb7 12. Bb2 Rfd8"
OPPOSITE = "1. e4 c5 2. Nf3 d6 3. d4 cxd4 4. Nxd4 Nf6 5. Nc3 a6 6. Be3 e5 7. Nb3 Be6 8. f3 Be7 9. Qd2 O-O 10. O-O-O Nbd7 11. g4 b5 12. g5 b4"


def pgn(moves, white, black):
    head = dict(Event="Fixture", Site="Chess.com", Date="2026.01.02", Round="1", White=white, Black=black, Result="1/2-1/2", TimeControl="180",
                Termination="Game drawn by agreement")
    return "\n".join(f'[{k} "{v}"]' for k, v in head.items()) + f"\n\n{moves} 1/2-1/2\n"


def played(number, moves, alpha_white=True, **changes):
    white, black = ("Alpha", "Beta") if alpha_white else ("Beta", "Alpha")
    return provider_game(number, pgn(moves, white, black), white=white, black=black, results=("agreed", "agreed"), **changes)


def style(client, **settings):
    return client.post(f"{API}/tools/playing-style/runs", json=dict(player="alpha", settings=dict(minGames=5, minReviewed=3) | settings)).json()


@pytest.fixture
def six(client, provider):
    provider.add("2026-01", *(played(n + 1, moves, white) for n, (moves, white) in enumerate(
        [(m, w) for w in (True, False) for m in (ITALIAN, QUEENS_OFF, OPPOSITE)])))
    client.post(f"{API}/players/import", json=dict(username="alpha"))
    return client


def test_too_few_games_say_how_many_there_are(six):
    found = style(six, minGames=7)
    assert (found["status"], found["errorCode"]) == ("unavailable", "TOO_FEW_GAMES")
    assert found["result"]["data"]["games"] == 6 and found["result"]["data"]["minGames"] == 7


def test_the_move_measures_match_a_hand_count(six):
    found = style(six)
    assert found["status"] == "partial" and found["result"]["data"]["missing"] == ["quality"]  # nothing reviewed yet
    moves = found["result"]["data"]["moves"]
    assert moves["castled"]["share"] == 1.0 and (moves["long"]["hits"], moves["long"]["n"]) == (1, 6)  # only Alpha's White game of the Najdorf
    assert moves["opposite"]["hits"] == 2 and moves["queensEarly"]["hits"] == 2 and moves["endgame"]["hits"] == 0
    assert moves["checks"]["mean"] == 2.8 and moves["checks"]["n"] == 6  # 2 checks in 12 moves once, none elsewhere
    assert moves["length"]["mean"] == 12.0 and moves["openings"]["families"] == 3
    assert moves["flank"]["n"] == 6 and moves["castled"]["low"] < 1.0  # an interval, not a certainty, from six games
    assert "DESCRIPTIVE_NOT_PERSONALITY" in found["result"]["warnings"]


def test_filters_and_reviews_change_the_answer(six, provider):
    white = style(six, color="white")
    assert white["errorCode"] == "TOO_FEW_GAMES" and white["result"]["data"]["games"] == 3
    assert six.post(f"{API}/tools/playing-style/runs", json=dict(player="alpha", settings=dict(minGames=3))).status_code == 422  # five at least
    for item in six.get(f"{API}/players/alpha/games").json()["items"][:3]:
        six.app.state.jobs.wait(six.post(f"{API}/games/{item['id']}/analyses", json={}).json()["id"])
    reviewed = style(six)
    assert reviewed["status"] == "completed" and reviewed["result"]["data"]["quality"]["n"] == 3
    assert six.post(f"{API}/tools/playing-style/runs", json=dict(player="alpha", settings=dict(color="green"))).status_code == 422


def test_a_new_game_gives_a_new_answer(six, provider):
    first = style(six)
    provider.add("2026-02", played(20, ITALIAN, end=1_770_000_000))
    six.post(f"{API}/players/alpha/sync", json={})
    second = style(six)
    assert second["id"] != first["id"] and second["result"]["data"]["games"] == 7


def test_time_use_reads_the_stored_clocks(client, provider):
    clocked = "1. e4 {[%clk 0:02:58]} 1... e5 {[%clk 0:02:59]} 2. Nf3 {[%clk 0:02:50]} 2... Nc6 {[%clk 0:02:57]} 3. Bc4 {[%clk 0:00:15]} 3... Bc5 {[%clk 0:02:50]}"
    games = [played(n + 1, clocked, n % 2 == 0) for n in range(4)]
    provider.add("2026-01", *games)
    client.post(f"{API}/players/import", json=dict(username="alpha"))
    found = client.post(f"{API}/tools/time-use/runs", json=dict(player="alpha", settings=dict(minGames=3))).json()
    assert found["status"] == "completed", found
    data = found["result"]["data"]
    assert data["games"] == 4 and data["think"]["n"] == 4 and data["lostOnTime"] is None  # all four were drawn
    # As White: 2, 8 and 155 s (2:50 down to 0:15); as Black: 1, 2 and 7 s.
    assert data["think"]["mean"] == round(((2 + 8 + 155) / 3 + (1 + 2 + 7) / 3) / 2, 1)
    assert client.post(f"{API}/tools/time-use/runs", json=dict(player="alpha", settings=dict(minGames=5))).json()["errorCode"] == "TOO_FEW_GAMES"
