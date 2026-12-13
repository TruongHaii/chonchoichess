"""The calibration workflow on SYNTHETIC examples made in this file. They test the method (split, baseline, validation,
rejection); they are not a model and no number from them is ever shown."""
import dataclasses
import json
import random

from fastapi.testclient import TestClient
import httpx
import pytest

from app.analysis import calibration, performance
from app.main import create
from tests.conftest import ORIGIN
from tests.fixtures import golden


def synthetic(players=200, games=6, seed=1, signal=True):
    rng, out = random.Random(seed), []
    for p in range(players):
        rating = rng.choice([rng.gauss(1300, 250), rng.gauss(1900, 150)])
        for g in range(games):
            skill = rating if signal else rng.gauss(1500, 300)
            acpl = max(5.0, 150 - 0.055 * skill + rng.gauss(0, 8))
            out.append(dict(player=f"p{p}", date=1_700_000_000 + (p * 7 + g * 911) % 5000 * 3600, rating=round(rating), timeClass="blitz", moves=rng.randint(20, 50),
                            accuracy=min(99.0, 30 + 0.03 * skill + rng.gauss(0, 3)), acpl=acpl, errorRate=max(0.0, 0.45 - 0.0002 * skill + rng.gauss(0, .03)),
                            blunderRate=max(0.0, 0.12 - 0.00005 * skill + rng.gauss(0, .01))))
    return out


DATASET = dict(name="synthetic-test", revision="1", license="none, made in the test")


def test_the_split_keeps_players_and_later_games_out_of_the_fit():
    train, test, info = calibration.split(synthetic())
    assert not {e["player"] for e in train} & {e["player"] for e in test}
    assert max(e["date"] for e in train) < min(e["date"] for e in test) == info["cutoff"]
    assert info["dropped"] > 0 and len(train) + len(test) + info["dropped"] == 1200


def test_a_model_is_kept_only_when_it_beats_the_median():
    card = calibration.train(synthetic(), DATASET)
    assert card["validated"] is True and card["validation"]["mae"] < card["baseline"]["mae"]
    assert card["split"]["by"] == "date and player" and card["timeClasses"] == ["blitz"] and set(card["ranges"]) == set(calibration.FEATURES)
    noise = calibration.train(synthetic(signal=False), DATASET)
    assert (noise["validated"], noise["reason"]) == (False, "NOT_BETTER_THAN_BASELINE")


def test_too_few_or_unusable_examples_give_no_model():
    few = calibration.train(synthetic(players=20), DATASET)
    assert (few["validated"], few["reason"]) == (False, "TOO_FEW_EXAMPLES")
    short = calibration.train([dict(e, moves=5) for e in synthetic(players=10)] + [dict(e, acpl=None) for e in synthetic(players=5)], DATASET)
    assert short["rejected"] == dict(TOO_SHORT=60, MISSING_INPUTS=30)
    with pytest.raises(ValueError):
        calibration.Model(few)


def test_the_estimate_is_a_rounded_range_and_unusual_games_are_refused():
    model = calibration.Model(calibration.train(synthetic(), DATASET))
    strong = dict(moves=30, accuracy=87.0, acpl=40.0, counts=dict(inaccuracy=2, mistake=0, blunder=1))
    weak = dict(moves=30, accuracy=70.0, acpl=78.0, counts=dict(inaccuracy=3, mistake=1, blunder=2))
    high, low = model.estimate(strong, "blitz"), model.estimate(weak, "blitz")
    assert high["available"] and high["low"] % 25 == 0 and high["high"] % 25 == 0 and high["low"] < high["high"]
    assert (high["low"] + high["high"]) > (low["low"] + low["high"]) and high["sampleSize"] == model.card["split"]["train"]
    assert model.estimate(dict(strong, moves=8))["reason"] == "OUT_OF_DISTRIBUTION"
    assert model.estimate(strong, "bullet")["reason"] == "OUT_OF_DISTRIBUTION"
    assert model.estimate(dict(strong, acpl=280.0))["reason"] == "OUT_OF_DISTRIBUTION"
    assert model.estimate(dict(strong, accuracy=None))["available"] is False


def test_the_command_writes_the_card_either_way(tmp_path):
    examples = tmp_path / "examples.jsonl"
    examples.write_text("\n".join(json.dumps(e) for e in synthetic()))
    card = tmp_path / "card.json"
    assert calibration.main([str(examples), str(card), "--name", "synthetic-test", "--revision", "1", "--license", "none"]) == 0
    saved = json.loads(card.read_text())
    assert saved["validated"] and saved["dataset"]["sha256"] == calibration.digest(examples)
    examples.write_text("\n".join(json.dumps(e) for e in synthetic(players=10)))
    assert calibration.main([str(examples), str(card), "--name", "x", "--revision", "1", "--license", "none"]) == 1


def test_the_app_shows_no_number_without_a_model_and_loads_one(config, provider, scripted, tmp_path):
    def reviewed(client, pgn=golden.MATE):
        game = client.post("/api/v1/games/import-pgn", json=dict(pgn=pgn)).json()["id"]
        run = client.post(f"/api/v1/games/{game}/analyses", json={}).json()["id"]
        client.app.state.jobs.wait(run)
        return game, client.get(f"/api/v1/analyses/{run}").json()
    try:
        with TestClient(create(config, transport=httpx.MockTransport(provider), make_engine=lambda: scripted), base_url=ORIGIN) as client:
            game, review = reviewed(client)
            assert review["summary"]["white"]["performance"]["reason"] == "NO_CALIBRATED_MODEL"
            assert client.post("/api/v1/tools/performance-rating/runs", json=dict(gameId=game)).json()["errorCode"] == "NO_CALIBRATED_MODEL"
        card = tmp_path / "card.json"
        card.write_text(json.dumps(calibration.train(synthetic(), DATASET)))
        broken = tmp_path / "broken.json"
        broken.write_text(json.dumps(calibration.train(synthetic(players=10), DATASET)))
        with TestClient(create(dataclasses.replace(config, calibration=broken), transport=httpx.MockTransport(provider), make_engine=lambda: scripted), base_url=ORIGIN):
            assert performance.installed() is None  # an unvalidated card shows no number
        with TestClient(create(dataclasses.replace(config, calibration=card), transport=httpx.MockTransport(provider), make_engine=lambda: scripted), base_url=ORIGIN) as client:
            old = client.post("/api/v1/tools/performance-rating/runs", json=dict(gameId=game)).json()
            assert old["errorCode"] == "OUT_OF_DISTRIBUTION"  # a review stored before the model is still asked at read time
            game, review = reviewed(client, golden.CASTLING)
            assert review["summary"]["white"]["performance"]["reason"] == "OUT_OF_DISTRIBUTION"  # four moves are too few
            assert review["summary"]["white"]["performance"]["modelVersion"] == "calibration_v1:synthetic-test@1"
            rated, _ = reviewed(client, golden.TIMEOUT.replace("[Event", '[WhiteElo "1500"]\n[Event'))
            examples = calibration.export(client.app.state.factory)
            assert [(e["rating"], len(e["player"])) for e in examples] == [(1500, 16)] and "Alpha" not in json.dumps(examples)
            found = client.post("/api/v1/tools/performance-rating/runs", json=dict(gameId=game)).json()
            assert found["status"] == "unavailable" and found["errorCode"] == "OUT_OF_DISTRIBUTION"
    finally:
        performance.install(None)
