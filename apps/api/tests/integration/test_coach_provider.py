"""The coach with a model: a stand-in Ollama over real local HTTP. Valid, repaired and fallback answers, limits, privacy."""
import json
import logging
import time

from fastapi.testclient import TestClient
import httpx
import pytest

from app.coach.provider import Ollama, local
from app.main import create
from tests.coach_helpers import API, answer, ask, player
from tests.conftest import ORIGIN
from tests.fixtures.fake_ollama import FakeOllama


@pytest.fixture
def ollama():
    with FakeOllama() as fake:
        yield fake


@pytest.fixture
def coached(config, provider, scripted, ollama):
    with TestClient(create(config, transport=httpx.MockTransport(provider), make_engine=lambda: scripted, coach=Ollama(ollama.url, ollama.model)), base_url=ORIGIN) as running:
        yield running


def grounded(loss: float) -> dict:
    return dict(summary="4.Nxe5 là sai lầm: Trắng bỏ lỡ việc bắt Mã ở d4.", claims=[
        dict(text=f"Cơ hội thắng của Trắng giảm {loss}%.", evidenceIds=["ply7:played"]), dict(text="Stockfish chọn Nxd4.", evidenceIds=["ply7:best"])],
        recommendations=[dict(san="Nxd4", pvId="pv:ply7:best", why="Bắt Mã đang không được bảo vệ đủ.")],
        boardAnnotations=[{"from": "f3", "to": "d4", "evidenceId": "ply7:best"}], uncertainties=["Đây là diễn giải, không phải đánh giá của engine."])


def loss_of(client, run) -> float:
    return round(next(m for m in client.get(f"{API}/analyses/{run}").json()["moves"] if m["ply"] == 7)["lossWinPct"], 1)


def test_the_status_names_the_local_model_and_never_a_remote_one(coached, ollama):
    status = coached.get(f"{API}/coach").json()
    assert status == dict(provider="ollama", model=ollama.model, endpoint=ollama.url, remote=False, available=True, reason=None, mode="model")


def test_a_valid_answer_is_stored_with_its_verified_line_and_what_was_sent(coached, provider, ollama, caplog):
    caplog.set_level(logging.DEBUG)
    (game, run), = player(coached, provider)
    ollama.answers.append(grounded(loss_of(coached, run)))
    found = ask(coached, kind="move", gameId=game, ply=7, runId=run, player="alpha", language="vi", level="beginner")
    assert found["status"] == "completed" and found["validation"] == "valid" and found["problems"] == []
    assert found["provider"] == "ollama" and found["model"] == ollama.model and found["gameId"] == game and found["ply"] == 7 and found["runId"] == run
    rec = found["answer"]["recommendations"][0]
    assert rec["san"] == "Nxd4" and rec["line"]["uci"][0] == "f3d4"
    sent = ollama.requests[0]
    assert sent["think"] is False and sent["format"]["required"] and sent["options"]["num_predict"] == coached.app.state.config.coach_tokens
    assert sent["messages"][0]["role"] == "system" and "Never invent moves" in sent["messages"][0]["content"]
    records = json.loads(sent["messages"][1]["content"])["records"]
    assert "ply7:best" in records["facts"] and "1. e4" not in sent["messages"][1]["content"]
    # The output format offers only the ids of this packet and the lines of the selected position, so the model cannot write others.
    claim = sent["format"]["properties"]["claims"]["items"]["properties"]
    assert set(claim["evidenceIds"]["items"]["enum"]) == set(records["facts"])
    assert sent["format"]["properties"]["recommendations"]["items"]["properties"]["pvId"]["enum"] == sorted(k for k in records["lines"] if k.startswith("pv:ply7:"))
    mark = sent["format"]["properties"]["boardAnnotations"]["items"]
    assert set(mark["properties"]) == {"evidenceId"} and "ply7:played" in mark["properties"]["evidenceId"]["enum"]  # the server draws the squares
    logged = " ".join(r.getMessage() for r in caplog.records)
    assert "Nxd4" not in logged and "Never invent" not in logged  # neither the prompt nor the answer is logged


def test_one_repair_then_a_valid_answer_is_marked_repaired(coached, provider, ollama):
    (game, run), = player(coached, provider)
    bad = grounded(47.3)  # an invented number
    ollama.answers += [bad, grounded(loss_of(coached, run))]
    found = ask(coached, kind="move", gameId=game, ply=7, runId=run, language="vi")
    assert found["validation"] == "repaired" and {p["code"] for p in found["problems"]} == {"NUMBER_MISMATCH"}
    repair = ollama.requests[1]["messages"]
    assert repair[-2]["role"] == "assistant" and "NUMBER_MISMATCH" in repair[-1]["content"] and len(ollama.requests) == 2


def test_two_bad_answers_fall_back_to_the_template_and_say_so(coached, provider, ollama):
    (game, run), = player(coached, provider)
    ollama.answers += ["not json", dict(grounded(1.0), summary="Nước tốt nhất là Qh5.")]
    found = ask(coached, kind="move", gameId=game, ply=7, runId=run, language="en")
    assert found["validation"] == "fallback" and len(ollama.requests) == 2  # one repair, never a third try
    assert {"INVALID_JSON"} <= {p["code"] for p in found["problems"]}
    assert found["answer"]["provider"]["fallback"] is True and "fixed template" in " ".join(found["answer"]["uncertainties"])
    assert found["answer"]["recommendations"][0]["san"] == "Nxd4"


def test_a_slow_model_times_out_into_the_template_within_its_budget(config, provider, scripted, ollama):
    import dataclasses
    ollama.delay = 10
    with TestClient(create(dataclasses.replace(config, coach_seconds=10), transport=httpx.MockTransport(provider), make_engine=lambda: scripted,
                           coach=Ollama(ollama.url, ollama.model)), base_url=ORIGIN) as client:
        client.app.state.coach.budget = dataclasses.replace(client.app.state.coach.budget, seconds=1.0)
        (game, run), = player(client, provider)
        begin = time.monotonic()
        found = ask(client, kind="game", gameId=game, runId=run, language="vi")
    assert time.monotonic() - begin < 6
    assert found["validation"] == "fallback" and {p["code"] for p in found["problems"]} == {"TIMEOUT"} and found["status"] == "completed"


def test_a_question_is_cancelled_while_the_model_thinks(coached, provider, ollama):
    (game, run), = player(coached, provider)
    ollama.delay = 30
    reply = coached.post(f"{API}/coach/questions", json=dict(kind="game", gameId=game, runId=run)).json()
    assert ollama.stalled.wait(10)
    begin = time.monotonic()
    cancelled = coached.post(f"{API}/coach/questions/{reply['id']}/cancel").json()
    assert cancelled["status"] == "cancelled" and time.monotonic() - begin < 3


def test_only_a_local_endpoint_is_used(config, provider, scripted):
    for url in ("http://192.168.1.5:11434", "https://127.0.0.1:11434", "http://example.com", "http://127.0.0.1:11434/v1/../x", "http://user@127.0.0.1:1"):
        with pytest.raises(ValueError):
            local(url)
        assert Ollama(url, "m").status()["reason"] == "ENDPOINT_NOT_LOCAL"
    assert local("http://[::1]:9") == ("::1", 9) and local("http://localhost") == ("localhost", 11434)


def test_without_a_model_the_coach_says_it_is_a_template(client, provider, ollama):
    status = client.get(f"{API}/coach").json()
    assert status["mode"] == "template" and status["available"] is False and status["reason"] == "TEMPLATE_ONLY"
    assert Ollama(ollama.url, "not-installed").status()["reason"] == "MODEL_NOT_INSTALLED"
    assert Ollama("http://127.0.0.1:9", "m").status()["reason"] == "NOT_RUNNING"
    (game, run), = player(client, provider)
    found = ask(client, kind="best", gameId=game, ply=7, runId=run, language="en")
    assert found["validation"] == "template" and found["provider"] == "template" and found["answer"]["provider"] == dict(name="template", model=None, fallback=False)


def test_a_move_named_in_a_question_is_checked_by_the_engine_before_any_claim(coached, provider, ollama, scripted):
    (game, run), = player(coached, provider)
    ollama.answers += ["{}", "{}"]
    before = len(scripted.calls)
    # h3 was never evaluated; Nxf7 is not legal here; Bxf7+ is already a stored candidate and needs no new search.
    found = ask(coached, kind="question", gameId=game, ply=7, runId=run, question="What if I played h3 here? Or Nxf7, or Bxf7+?", language="en")
    facts = coached.app.state.coach.get(found["id"]).evidence_json["facts"]
    tries = {f["san"]: f for k, f in facts.items() if k.startswith("ply7:try")}
    assert set(tries) == {"h3"} and tries["h3"]["checkedNow"] and tries["h3"]["pvId"] == "pv:ply7:try1"
    searched = [call for call in scripted.calls[before:] if call[3]]
    assert [[m.uci() for m in call[3]] for call in searched] == [["h2h3"]] and searched[0][1].depth == 16
    records = json.loads(ollama.requests[0]["messages"][1]["content"])["records"]
    assert "ply7:try1" in records["facts"]  # the model sees the check before it answers
    assert found["validation"] == "fallback" and any("h3" in c["text"] for c in found["answer"]["claims"])


def test_a_named_move_is_marked_unchecked_without_an_engine(config, provider, scripted, ollama):
    import dataclasses
    with TestClient(create(dataclasses.replace(config, engine=None), transport=httpx.MockTransport(provider), make_engine=lambda: scripted,
                           coach=Ollama(ollama.url, ollama.model)), base_url=ORIGIN) as client:
        (game, run), = player(client, provider)
        client.app.state.coach._engine = None
        found = ask(client, kind="question", gameId=game, ply=7, runId=run, question="Was h3 good?", language="en")
    assert "Not checked: h3" in found["answer"]["uncertainties"]


def test_history_persists_and_can_be_cleared_and_exported(coached, provider, ollama):
    (game, run), = player(coached, provider)
    ollama.answers.append(grounded(loss_of(coached, run)))
    first = ask(coached, kind="move", gameId=game, ply=7, runId=run, language="vi")
    second = ask(coached, kind="game", gameId=game, runId=run, language="en")
    history = coached.get(f"{API}/coach/history", params=dict(gameId=game)).json()["items"]
    assert [h["id"] for h in history] == [first["id"], second["id"]]
    export = coached.get(f"{API}/coach/export").json()
    text = json.dumps(export)
    assert len(export["messages"]) == 2 and "sqlite" not in text and "11434" not in text and "endpoint" not in text
    assert coached.delete(f"{API}/coach/history", params=dict(gameId=game)).json() == dict(deleted=1)
    assert coached.get(f"{API}/coach/history", params=dict(gameId=game)).json()["items"] == []


@pytest.mark.parametrize("body, code", [
    (dict(kind="move"), "COACH_SCOPE"), (dict(kind="question", ply=7), "COACH_QUESTION"), (dict(kind="plan"), "COACH_SCOPE"), (dict(kind="move", ply=99), "PLY_OUT_OF_RANGE")])
def test_a_question_without_its_selection_is_refused(client, provider, body, code):
    (game, run), = player(client, provider)
    reply = client.post(f"{API}/coach/questions", json=dict(body, gameId=None if body.get("kind") == "plan" else game) if "ply" in body or body["kind"] != "move" else body)
    assert reply.status_code == 422 and reply.json()["error"]["code"] == code


@pytest.mark.parametrize("text, closed", [('{"summary": "Ngắn.", "claims": []', '{"summary": "Ngắn.", "claims": []}'), ('{"summary": "Ng', None)])
def test_a_model_stuck_writing_blank_space_is_stopped_at_once(ollama, text, closed):
    from app.coach.provider import Budget, ProviderFailed
    ollama.answers.append(text)
    ollama.padding = 3000  # six seconds of blank lines if nobody stops reading
    begin = time.monotonic()
    model = Ollama(ollama.url, ollama.model)
    if closed:
        assert model.complete("s", [dict(role="user", content="q")], {}, Budget(seconds=30, tokens=1400, context=8192), lambda: False) == closed
    else:
        with pytest.raises(ProviderFailed) as stuck:
            model.complete("s", [dict(role="user", content="q")], {}, Budget(seconds=30, tokens=1400, context=8192), lambda: False)
        assert stuck.value.code == "STALLED"
    assert time.monotonic() - begin < 2


def test_only_the_summary_and_the_claims_are_required_so_a_model_can_end_its_answer():
    from app.coach import validate
    assert validate.SCHEMA["required"] == ["summary", "claims"]
    draft, problems = validate.Draft.model_validate(dict(summary="x", claims=[])), []
    assert draft.recommendations == [] and draft.boardAnnotations == [] and draft.uncertainties == []



def test_history_belongs_to_the_player_who_asked(coached, provider, ollama):
    (game, run), = player(coached, provider)
    mine = ask(coached, kind="move", gameId=game, ply=7, runId=run, language="en", player="alpha")
    plain = ask(coached, kind="game", gameId=game, runId=run, language="en")
    read = lambda **who: [h["id"] for h in coached.get(f"{API}/coach/history", params=dict(gameId=game, **who)).json()["items"]]
    assert read(player="alpha") == [mine["id"]] and read() == [plain["id"]]  # never another player's personal answer
    assert coached.delete(f"{API}/coach/history", params=dict(gameId=game, player="alpha")).json() == dict(deleted=1)
    assert read(player="alpha") == [] and read() == [plain["id"]]
